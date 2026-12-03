"""시간대 단위 모델 (E2: 출근/낮/퇴근 시간대 합계를 직접 예측) + 분위수 모델 (E3: '넉넉한' 예측).

왜?
  - 1시간×대여소 단위는 우연성이 커서(오차의 ~85%가 줄일 수 없는 부분) 시간별 예측을 더하면 오차가 쌓인다.
  - 재배치는 시간대 단위로 결정하므로, 시간대 합계를 바로 맞히는 게 목적에 맞다.
  - 덜 채우는 손해(못 빌림)가 더 채우는 손해(몇 대 남음)보다 크므로, 평균 대신 높은 분위수로 계획하는 게 낫다.

한 행 = 대여소 × 날짜 × 시간대(am 6~10, day 10~16, pm 16~20)
피처는 모두 "전날까지" 알 수 있는 값 (전날 계획용). 날씨는 관측값으로 학습, 운영 때는 예보값을 넣는다 (E7: 순유출 성능 차이 없음).

사용법: python src/window_model.py
출력: models/win_*.txt, models/results_window.json, ../backend/artifacts/window_forecasts.parquet, ../docs/experiments.md
"""
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from features import P, TRAIN_END, VALID_END

MODELS = Path("models")
OUT = Path("../backend/artifacts")
DOCS = Path("../docs/experiments.md")
WINDOWS = {"am": (6, 10), "day": (10, 16), "pm": (16, 20)}
QUANTILES = [0.6, 0.7, 0.8]
TARGETS = ["rentals", "returns", "net"]

PARAMS = {
    "learning_rate": 0.03, "num_leaves": 127, "min_data_in_leaf": 100, "feature_fraction": 0.8,
    "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0, "max_cat_to_onehot": 4,
    "cat_smooth": 20, "verbose": -1, "num_threads": 16,
}


def build_window_table() -> pd.DataFrame:
    h = pd.read_parquet(P / "hourly.parquet")
    h["st"] = h.st.astype(str)
    h["date"] = h.ts.dt.normalize()
    h["window"] = pd.cut(h.hour, bins=[-1, 5, 9, 15, 19, 23], labels=["night", "am", "day", "pm", "eve"]).astype(str)
    h = h[h.window.isin(WINDOWS)]
    g = h.groupby(["st", "date", "window"], observed=True)
    df = g.agg(
        rentals=("rentals", "sum"), returns=("returns", "sum"), n_hours=("hour", "size"),
        is_outage=("is_outage", "max"), dow=("dow", "first"), month=("month", "first"),
        is_holiday=("is_holiday", "first"), is_offday=("is_offday", "first"),
        temp=("temp", "mean"), feels_like=("feels_like", "mean"), precip=("precip", "sum"),
        precip_max=("precip", "max"), snowfall=("snowfall", "sum"), humidity=("humidity", "mean"),
        wind=("wind", "mean"),
    ).reset_index()
    full_hours = df.window.map({k: e - s for k, (s, e) in WINDOWS.items()})
    df = df[df.n_hours == full_hours].drop(columns="n_hours")   # 운영 시작·종료일의 일부 시간대는 제외
    df["net"] = df.rentals - df.returns
    return df


def add_features(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = df.sort_values(["st", "window", "date"]).reset_index(drop=True)
    # 장애일은 값이 없음 → 과거 피처 계산 시 결측
    obs = df[TARGETS].astype("float32")
    obs[df.is_outage.eq(1).to_numpy()] = np.nan
    key = [df.st, df.window]
    feats = {}
    # 날짜가 빠진 구간(운영 중단)이 있을 수 있어 '행 이동'이 아니라 '날짜 기준'으로 맞춘다
    idx = pd.MultiIndex.from_frame(df[["st", "window", "date"]])
    lookup = {t: pd.Series(obs[t].to_numpy(), index=idx) for t in TARGETS}

    def lag_days(t: str, d: int) -> np.ndarray:
        shifted = pd.MultiIndex.from_arrays([df.st, df.window, df.date - pd.Timedelta(days=d)])
        return lookup[t].reindex(shifted).to_numpy()

    for t in TARGETS:
        for d in (1, 2, 7, 14, 364):
            feats[f"{t}_lag{d}d"] = lag_days(t, d)
        feats[f"{t}_same_dow_4w"] = np.nanmean(np.stack([lag_days(t, 7 * i) for i in range(1, 5)]), axis=0)
        feats[f"{t}_same_dow_1y"] = np.nanmean(np.stack([lag_days(t, 364 + d) for d in (-7, 0, 7)]), axis=0)
        s1 = pd.Series(lag_days(t, 1))
        for w in (7, 28):
            feats[f"{t}_mean{w}d"] = s1.groupby(key).transform(lambda x: x.rolling(w, min_periods=max(3, w // 4)).mean()).to_numpy()
        feats[f"{t}_std28d"] = s1.groupby(key).transform(lambda x: x.rolling(28, min_periods=7).std()).to_numpy()
    f = pd.DataFrame(feats).astype("float32")
    df = pd.concat([df, f], axis=1)
    for t in TARGETS:
        df[f"{t}_trend"] = (df[f"{t}_mean7d"] / (df[f"{t}_mean28d"].abs() + 0.5)).astype("float32")

    # 도시 전체 최근 수준·작년 대비
    city = df[df.is_outage == 0].groupby(["date", "window"]).rentals.sum().unstack()
    city = city.reindex(pd.date_range(city.index.min(), city.index.max(), freq="D"))
    c = {}
    for w in WINDOWS:
        s = city[w].shift(1)
        c[w] = pd.DataFrame({
            "city_mean7d": s.rolling(7, min_periods=3).mean(),
            "city_mean28d": s.rolling(28, min_periods=7).mean(),
            "city_yoy": s.rolling(28, min_periods=7).mean() / city[w].shift(365).rolling(28, min_periods=7).mean(),
        })
    cityf = pd.concat(c, names=["window", "date"]).reset_index()
    df = df.merge(cityf, on=["window", "date"], how="left")

    # 타깃 인코딩 (학습 기간만)
    tr = df[(df.date < TRAIN_END) & (df.is_outage == 0)]
    te = tr.groupby(["st", "window", "is_offday"])[TARGETS].mean().add_prefix("te_").reset_index()
    df = df.merge(te, on=["st", "window", "is_offday"], how="left")

    st = pd.read_parquet(P / "stations.parquet")[["st", "lat", "lon", "gu"]]
    st["gu"] = st.gu.astype("category").cat.codes.astype("int8")
    df = df.merge(st, on="st", how="left")
    df["window_id"] = df.window.map({"am": 0, "day": 1, "pm": 2}).astype("int8")
    df["st_cat"] = df.st.astype("category")

    cols = (["st_cat", "lat", "lon", "gu", "window_id", "dow", "month", "is_holiday", "is_offday",
             "temp", "feels_like", "precip", "precip_max", "snowfall", "humidity", "wind",
             "city_mean7d", "city_mean28d", "city_yoy"]
            + list(f.columns) + [f"{t}_trend" for t in TARGETS] + [f"te_{t}" for t in TARGETS])
    return df, cols


def fit(tr, va, cols, y_tr, y_va, objective, alpha=None, rounds=None):
    params = {**PARAMS, "objective": objective}
    if alpha is not None:
        params["alpha"] = alpha
    dtr = lgb.Dataset(tr[cols], y_tr, categorical_feature=["st_cat"])
    if rounds is not None:
        return lgb.train(params, dtr, rounds)
    dva = lgb.Dataset(va[cols], y_va, reference=dtr)
    metric = "quantile" if objective == "quantile" else "l1"
    params["metric"] = metric
    return lgb.train(params, dtr, 5000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])


def fit_refit(tr, va, cols, target, objective, alpha=None):
    """9월로 반복 횟수를 정하고, 9월까지 포함해 다시 학습."""
    m = fit(tr, va, cols, tr[target], va[target], objective, alpha)
    best = max(m.best_iteration, 50)
    trva = pd.concat([tr, va])
    return fit(trva, None, cols, trva[target], None, objective, alpha, rounds=int(best * 1.1)), best


def window_metrics(te: pd.DataFrame, pred: dict[str, np.ndarray]) -> dict[str, float]:
    out = {}
    for t in TARGETS:
        if t in pred:
            out[f"{t}_MAE"] = float(np.mean(np.abs(te[t].to_numpy() - pred[t])))
    y = te.net.to_numpy()
    if "net" in pred:
        big = np.abs(y) >= 3
        out["net_sign_acc(|net|>=3)"] = float(np.mean(np.sign(y[big]) == np.sign(pred["net"][big])))
        top = np.abs(y) >= np.quantile(np.abs(y), 0.95)
        out["net_MAE_top5%"] = float(np.mean(np.abs(y[top] - pred["net"][top])))
    return out


def main() -> None:
    t0 = time.time()
    MODELS.mkdir(exist_ok=True)
    df = build_window_table()
    df, cols = add_features(df)
    ok = df.is_outage == 0
    tr, va, te = df[ok & (df.date < TRAIN_END)], df[ok & (df.date >= TRAIN_END) & (df.date < VALID_END)], df[ok & (df.date >= VALID_END)]
    print(f"시간대 테이블 {len(df):,}행 | 피처 {len(cols)} | train {len(tr):,} valid {len(va):,} test {len(te):,} | {time.time() - t0:.0f}s", flush=True)

    rows = {}
    # 베이스라인: 평균 방식(대여소×시간대×휴일 평균), 최근 4주 같은 요일
    rows["평균 방식 (대여소×시간대×휴일 평균)"] = window_metrics(te, {t: te[f"te_{t}"].fillna(0).to_numpy() for t in TARGETS})
    rows["최근 4주 같은 요일 평균"] = window_metrics(te, {t: te[f"{t}_same_dow_4w"].fillna(te[f"te_{t}"]).fillna(0).to_numpy() for t in TARGETS})

    # 기존: 1시간 모델 예측을 시간대로 합산
    hourly = pd.read_parquet(OUT / "forecasts.parquet")
    hourly["date"] = hourly.ts.dt.normalize()
    hourly["window"] = pd.cut(hourly.ts.dt.hour, bins=[-1, 5, 9, 15, 19, 23], labels=["night", "am", "day", "pm", "eve"]).astype(str)
    hs = hourly[hourly.window.isin(WINDOWS)].groupby(["st", "date", "window"])[["pred_rentals", "pred_returns", "pred_net"]].sum().reset_index()
    tem = te.merge(hs, on=["st", "date", "window"], how="left")
    rows["기존: 1시간 모델 합산"] = window_metrics(tem, {"rentals": tem.pred_rentals.fillna(0).to_numpy(),
                                                    "returns": tem.pred_returns.fillna(0).to_numpy(),
                                                    "net": tem.pred_net.fillna(0).to_numpy()})

    preds, notes = {}, []
    for t in TARGETS:
        t1 = time.time()
        m, best = fit_refit(tr, va, cols, t, "regression_l1" if t == "net" else "regression")
        p = m.predict(te[cols])
        preds[t] = p if t == "net" else np.clip(p, 0, None)
        m.save_model(str(MODELS / f"win_{t}.txt"))
        pd.Series(m.feature_importance("gain"), index=cols).sort_values(ascending=False).to_csv(MODELS / f"importance_win_{t}.csv")
        notes.append(f"시간대 모델 {t}: best_iter {best}, {time.time() - t1:.0f}s")
        print(notes[-1], flush=True)
    rows["시간대 모델 (LightGBM)"] = window_metrics(te, preds)

    qpreds = {}
    for q in QUANTILES:
        t1 = time.time()
        m, best = fit_refit(tr, va, cols, "net", "quantile", alpha=q)
        qpreds[q] = m.predict(te[cols])
        m.save_model(str(MODELS / f"win_net_q{int(q * 100)}.txt"))
        cover = float(np.mean(te.net.to_numpy() <= qpreds[q]))
        notes.append(f"분위수 {q}: 실제값이 예측 이하인 비율 {cover:.1%} (목표 {q:.0%}), best_iter {best}, {time.time() - t1:.0f}s")
        print(notes[-1], flush=True)

    for name, r in rows.items():
        print(name, {k: round(v, 3) for k, v in r.items()})

    # 백엔드용 내보내기
    out = te[["st", "date", "window", "rentals", "returns", "net"]].copy()
    out["pred_rentals"], out["pred_returns"], out["pred_net"] = preds["rentals"], preds["returns"], preds["net"]
    for q in QUANTILES:
        out[f"pred_net_q{int(q * 100)}"] = qpreds[q]
    out["base_net"] = te.te_net.fillna(0).to_numpy()
    out = out.astype({c: "float32" for c in out.columns if c.startswith(("pred_", "base_"))})
    out.to_parquet(OUT / "window_forecasts.parquet", index=False)
    meta_path = OUT / "meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["model"]["name"] = "LightGBM 시간대 모델 + 분위수(70%)"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    (MODELS / "results_window.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    keys = sorted({k for r in rows.values() for k in r})
    lines = [f"\n## E2/E3 시간대 단위 모델 + 분위수 ({time.strftime('%Y-%m-%d %H:%M')})",
             f"- 한 행 = 대여소×날짜×시간대(출근 6~10 / 낮 10~16 / 퇴근 16~20). 학습 ~9월(재학습), 테스트 10월 {len(te):,}행, 피처 {len(cols)}개",
             "", "| 모델 | " + " | ".join(keys) + " |", "|---" * (len(keys) + 1) + "|"]
    for name, r in rows.items():
        lines.append(f"| {name} | " + " | ".join(f"{r[k]:.3f}" if k in r else "-" for k in keys) + " |")
    lines += [""] + [f"- {n}" for n in notes]
    with DOCS.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"완료 {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
