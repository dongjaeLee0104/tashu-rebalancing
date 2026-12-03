"""실시간용 시간대 모델: '그날 실제로 구할 수 있는 정보'만 사용한다.

실시간에서 구할 수 있는 것
  - 이용 기록: 공개 데이터는 한 달 단위로 늦게 올라온다 → 예측하는 날 기준 '전전달 말'까지만 사용
               (예: 12월 9일 예측 → 10월 31일까지의 기록). 이 날짜를 cutoff 라고 부른다.
  - 날씨: 기상청 예보 (학습은 관측값, 시험은 전날 예보로 → E7에서 차이가 거의 없음을 확인)
  - 달력: 요일, 공휴일
쓰지 않는 것: 어제·지난주 기록 (실시간에서는 운영사만 가지고 있음)

피처
  - 대여소 최근 수준: cutoff 직전 28일 / 91일 평균, 같은 요일 8주 평균, 같은 평일·휴일 8주 평균, 표준편차
  - 작년 같은 때: 364일 전 같은 요일, 그 앞뒤 1주 평균
  - 성장 추세: 대여소·도시 전체의 '최근 28일 ÷ 작년 같은 기간' (타슈 이용이 1년에 60% 늘었기 때문)
  - 도시 전체 작년 같은 때 수준, cutoff 이후 지난 일수
  - 대여소×시간대×휴일 평균(학습 기간), 위치, 날씨, 달력

사용법: python src/live_model.py
출력: models/live_*.txt, models/live_features.json, models/window_fc_live.parquet, ../docs/experiments.md
"""
import json
import time

import lightgbm as lgb
import numpy as np
import pandas as pd

import window_model as wm
from features import P, TRAIN_END, VALID_END
from weather_experiment import window_weather, with_weather

T = wm.TARGETS


def cutoff_of(date: pd.Series) -> pd.Series:
    """예측하는 날 → 사용할 수 있는 기록의 끝(그 날짜 '전'까지). 전달 1일 = 전전달 말까지."""
    return (date.dt.to_period("M") - 1).dt.start_time


def _period_stats(obs: pd.DataFrame, cutoffs, days: int, by: list[str], prefix: str, shift_days: int = 0) -> pd.DataFrame:
    """각 cutoff 마다 [cutoff - days - shift, cutoff - shift) 기간의 평균."""
    out = []
    for c in cutoffs:
        end = c - pd.Timedelta(days=shift_days)
        x = obs[(obs.date >= end - pd.Timedelta(days=days)) & (obs.date < end)]
        g = x.groupby(by, observed=True)[T].mean().add_prefix(prefix).reset_index()
        g["cutoff"] = c
        out.append(g)
    return pd.concat(out, ignore_index=True)


def add_live_features(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = df.sort_values(["st", "window", "date"]).reset_index(drop=True)
    df["cutoff"] = cutoff_of(df.date)
    obs = df[["st", "window", "date", "dow", "is_offday", *T]].copy()
    obs.loc[df.is_outage.eq(1).to_numpy(), T] = np.nan          # 장애일은 기록 없음 취급
    cutoffs = sorted(df.cutoff.unique())
    sw = ["st", "window"]

    feats = [
        (_period_stats(obs, cutoffs, 28, sw, "r28_"), sw),
        (_period_stats(obs, cutoffs, 91, sw, "r91_"), sw),
        (_period_stats(obs, cutoffs, 56, sw + ["dow"], "rdow_"), sw + ["dow"]),
        (_period_stats(obs, cutoffs, 56, sw + ["is_offday"], "rday_"), sw + ["is_offday"]),
        (_period_stats(obs, cutoffs, 28, sw, "ly28_", shift_days=364), sw),
    ]
    for f, keys in feats:
        df = df.merge(f, on=keys + ["cutoff"], how="left")
    std = []
    for c in cutoffs:
        x = obs[(obs.date >= c - pd.Timedelta(days=56)) & (obs.date < c)]
        g = x.groupby(sw, observed=True).rentals.std().rename("rstd_rentals").reset_index()
        g["cutoff"] = c
        std.append(g)
    df = df.merge(pd.concat(std), on=sw + ["cutoff"], how="left")

    # 작년 같은 때 (364일 전은 항상 cutoff 이전이라 실시간에서도 쓸 수 있음)
    idx = pd.MultiIndex.from_frame(obs[["st", "window", "date"]])
    for t in T:
        s = pd.Series(obs[t].to_numpy(), index=idx)

        def lag(d: int) -> np.ndarray:
            return s.reindex(pd.MultiIndex.from_arrays([df.st, df.window, df.date - pd.Timedelta(days=d)])).to_numpy()

        df[f"ly_{t}"] = lag(364)
        df[f"ly_dow_{t}"] = np.nanmean(np.stack([lag(357), lag(364), lag(371)]), axis=0)
        df[f"st_yoy_{t}"] = (df[f"r28_{t}"] + 0.5) / (df[f"ly28_{t}"] + 0.5)

    # 도시 전체: 최근 28일 수준, 작년 같은 기간 대비, 작년 같은 날 수준
    city = obs.groupby(["date", "window"]).rentals.sum(min_count=1).unstack()
    city = city.reindex(pd.date_range(city.index.min(), city.index.max(), freq="D"))
    rows = []
    for c in cutoffs:
        now = city[(city.index >= c - pd.Timedelta(days=28)) & (city.index < c)].mean()
        ly = city[(city.index >= c - pd.Timedelta(days=28 + 364)) & (city.index < c - pd.Timedelta(days=364))].mean()
        for w in wm.WINDOWS:
            rows.append({"cutoff": c, "window": w, "city_r28": now[w], "city_yoy": now[w] / ly[w] if ly[w] > 0 else np.nan})
    df = df.merge(pd.DataFrame(rows), on=["cutoff", "window"], how="left")
    cly = city.rolling(15, center=True, min_periods=5).mean()          # 작년 같은 날 앞뒤 1주 평균
    cly.index = cly.index + pd.Timedelta(days=364)
    cly = cly.stack().rename("city_ly").reset_index().rename(columns={"level_0": "date"})
    df = df.merge(cly, on=["date", "window"], how="left")
    df["city_expect"] = df.city_ly * df.city_yoy                       # 작년 같은 때 × 성장률
    df["gap_days"] = (df.date - df.cutoff).dt.days.astype("int16")

    # 타깃 인코딩 (학습 기간만), 위치, 범주
    tr = df[(df.date < wm.TRAIN_END) & (df.is_outage == 0)]
    te = tr.groupby(["st", "window", "is_offday"])[T].mean().add_prefix("te_").reset_index()
    df = df.merge(te, on=["st", "window", "is_offday"], how="left")
    st = pd.read_parquet(P / "stations.parquet")[["st", "lat", "lon", "gu"]]
    st["gu"] = st.gu.astype("category").cat.codes.astype("int8")
    df = df.merge(st, on="st", how="left")
    df["window_id"] = df.window.map({"am": 0, "day": 1, "pm": 2}).astype("int8")
    df["st_cat"] = df.st.astype("category")

    cols = (["st_cat", "lat", "lon", "gu", "window_id", "dow", "month", "is_holiday", "is_offday", "gap_days",
             "temp", "feels_like", "precip", "precip_max", "snowfall", "humidity", "wind",
             "city_r28", "city_yoy", "city_ly", "city_expect", "rstd_rentals"]
            + [f"{p}{t}" for p in ("r28_", "r91_", "rdow_", "rday_", "ly28_", "ly_", "ly_dow_", "st_yoy_", "te_") for t in T])
    num = [c for c in cols if c != "st_cat"]
    df[num] = df[num].astype("float32")
    return df, cols


def main() -> None:
    t0 = time.time()
    df, cols = add_live_features(wm.build_window_table())
    ok = df.is_outage == 0
    tr = df[ok & (df.date < TRAIN_END)]
    va = df[ok & (df.date >= TRAIN_END) & (df.date < VALID_END)]
    te = df[ok & (df.date >= VALID_END)]
    print(f"실시간용 테이블 {len(df):,}행 | 피처 {len(cols)} | train {len(tr):,} valid {len(va):,} test {len(te):,} | {time.time() - t0:.0f}s", flush=True)
    (wm.MODELS / "live_features.json").write_text(json.dumps(cols, ensure_ascii=False), encoding="utf-8")

    fc_d1 = window_weather(P / "weather_fc_d1.parquet")
    te_d1 = with_weather(te, fc_d1)

    preds, notes = {}, []
    for t in T:
        t1 = time.time()
        m, best = wm.fit_refit(tr, va, cols, t, "regression_l1" if t == "net" else "regression")
        m.save_model(str(wm.MODELS / f"live_{t}.txt"))
        p = m.predict(te_d1[cols])
        preds[t] = p if t == "net" else np.clip(p, 0, None)
        pd.Series(m.feature_importance("gain"), index=cols).sort_values(ascending=False).to_csv(wm.MODELS / f"importance_live_{t}.csv")
        notes.append(f"실시간용 {t}: best_iter {best}, {time.time() - t1:.0f}s")
        print(notes[-1], flush=True)
    t1 = time.time()
    mq, best = wm.fit_refit(tr, va, cols, "net", "quantile", alpha=0.7)
    mq.save_model(str(wm.MODELS / "live_net_q70.txt"))
    q70 = mq.predict(te_d1[cols])
    notes.append(f"실시간용 분위수 0.7: 실제값이 예측 이하인 비율 {np.mean(te.net.to_numpy() <= q70):.1%}, best_iter {best}, {time.time() - t1:.0f}s")
    print(notes[-1], flush=True)

    # 비교: 평균 방식, 기존 시간대 모델(관측 날씨 / 전날 예보), 실시간용 모델(전날 예보)
    rows = {"평균 방식 (대여소×시간대×휴일 평균)": wm.window_metrics(te, {t: te[f"te_{t}"].fillna(0).to_numpy() for t in T})}
    key = ["st", "date", "window"]
    for name, path in (("기존 시간대 모델 (어제 기록 사용, 관측 날씨)", wm.OUT / "window_forecasts.parquet"),
                       ("기존 시간대 모델 (어제 기록 사용, 전날 예보)", wm.MODELS / "window_fc_d1.parquet")):
        old = te[key + T].merge(pd.read_parquet(path)[key + [f"pred_{t}" for t in T]], on=key, how="left")
        rows[name] = wm.window_metrics(old, {t: old[f"pred_{t}"].fillna(0).to_numpy() for t in T})
    rows["실시간용 모델 (전전달까지 기록, 전날 예보)"] = wm.window_metrics(te, preds)
    for name, r in rows.items():
        print(name, {k: round(v, 3) for k, v in r.items()}, flush=True)

    out = te[key + T].copy()
    out["pred_rentals"], out["pred_returns"], out["pred_net"] = preds["rentals"], preds["returns"], preds["net"]
    out["pred_net_q70"] = q70
    out["base_net"] = te.te_net.fillna(0).to_numpy()
    out.astype({c: "float32" for c in out.columns if c.startswith(("pred_", "base_"))}) \
       .to_parquet(wm.MODELS / "window_fc_live.parquet", index=False)

    (wm.MODELS / "results_live.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    keys = sorted({k for r in rows.values() for k in r})
    lines = [f"\n## 실시간용 모델 ({time.strftime('%Y-%m-%d %H:%M')})",
             "- 실시간에서 구할 수 있는 정보만 사용: 이용 기록은 전전달 말까지(공개 데이터 지연), 날씨는 전날 예보, 달력",
             f"- 학습 ~9월(재학습), 테스트 10월 {len(te):,}행, 피처 {len(cols)}개", "",
             "| 모델 | " + " | ".join(keys) + " |", "|---" * (len(keys) + 1) + "|"]
    for name, r in rows.items():
        lines.append(f"| {name} | " + " | ".join(f"{r[k]:.3f}" if k in r else "-" for k in keys) + " |")
    lines += [""] + [f"- {n}" for n in notes]
    with wm.DOCS.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"완료 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
