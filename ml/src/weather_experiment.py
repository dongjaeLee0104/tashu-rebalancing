"""날씨 실험 (E7): 실제 운영에서는 관측 날씨가 아니라 '예보'만 알 수 있다.

A. 10월(기존 시험 기간): 이미 학습한 시간대 모델에 관측 날씨 대신 예보(d0/d1/d2)를 넣어 성능 비교. 재학습 없음.
B. 2026년 여름(6~8월, 장마철): 비 오는 날이 많은 기간으로 따로 시험. 2026-04까지 학습, 5월로 반복 횟수 결정.
   - 관측 날씨로 학습 → 관측 날씨로 시험 (지금까지의 방식, 낙관적)
   - 관측 날씨로 학습 → 전날 예보로 시험 (실제 운영 조건)
   - 날씨 없이 학습·시험 (날씨가 얼마나 도움이 되는지)
   - 전날 예보로 학습 → 전날 예보로 시험 (모델이 예보의 부정확함까지 배우게)

  d0 = 당일 몇 시간 전 예보, d1 = 하루 전 예보(전날 계획과 같은 조건), d2 = 이틀 전 예보

사용법: python src/weather_experiment.py
출력: models/results_weather.json, models/window_fc_d1.parquet(재배치 시뮬레이션용), ../docs/experiments.md
"""
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

import window_model as wm
from features import P, VALID_END

WEATHER_COLS = ["temp", "feels_like", "precip", "precip_max", "snowfall", "humidity", "wind"]
RAIN_MM = 1.0  # 시간대 강수량이 이 이상이면 '비 온 시간대'
FAST = {**wm.PARAMS, "learning_rate": 0.06}


def window_weather(path: Path) -> pd.DataFrame:
    w = pd.read_parquet(path)
    w["date"] = w.ts.dt.normalize()
    h = w.ts.dt.hour
    w["window"] = np.select([(h >= s) & (h < e) for s, e in wm.WINDOWS.values()], list(wm.WINDOWS), "x")
    w = w[w.window != "x"]
    return w.groupby(["date", "window"]).agg(
        temp=("temp", "mean"), feels_like=("feels_like", "mean"), precip=("precip", "sum"),
        precip_max=("precip", "max"), snowfall=("snowfall", "sum"), humidity=("humidity", "mean"),
        wind=("wind", "mean"),
    ).reset_index()


def with_weather(df: pd.DataFrame, ww: pd.DataFrame) -> pd.DataFrame:
    out = df.drop(columns=WEATHER_COLS).merge(ww, on=["date", "window"], how="left")
    out.index = df.index
    return out


def metrics(te: pd.DataFrame, pred: dict[str, np.ndarray], rainy: np.ndarray, missed: np.ndarray) -> dict[str, float]:
    r = wm.window_metrics(te, pred)
    for name, mask in (("rain", rainy), ("missed", missed)):
        if mask.sum() == 0:
            continue
        for t in pred:
            r[f"{t}_MAE_{name}"] = float(np.mean(np.abs(te[t].to_numpy()[mask] - pred[t][mask])))
    return r


def part_a(fc: dict[str, pd.DataFrame]) -> tuple[dict, list[str]]:
    df, cols = wm.add_features(wm.build_window_table())
    te = df[(df.is_outage == 0) & (df.date >= VALID_END)].copy()
    models = {t: lgb.Booster(model_file=str(wm.MODELS / f"win_{t}.txt")) for t in wm.TARGETS}
    qmodels = {q: lgb.Booster(model_file=str(wm.MODELS / f"win_net_q{q}.txt")) for q in (60, 70, 80)}
    rainy = (te.precip >= RAIN_MM).to_numpy()
    d1 = with_weather(te, fc["d1"])
    missed = rainy & (d1.precip < RAIN_MM).to_numpy()
    rows = {}
    for src in ("obs", "d0", "d1", "d2"):
        x = te if src == "obs" else with_weather(te, fc[src])
        pred = {t: models[t].predict(x[cols]) for t in wm.TARGETS}
        for t in ("rentals", "returns"):
            pred[t] = np.clip(pred[t], 0, None)
        rows[src] = metrics(te, pred, rainy, missed)
        rows[src]["q70_cover"] = float(np.mean(te.net.to_numpy() <= qmodels[70].predict(x[cols])))
        print("A", src, {k: round(v, 3) for k, v in rows[src].items()}, flush=True)
        if src == "d1":   # 재배치 시뮬레이션용: 전날 예보로 만든 예측
            out = te[["st", "date", "window", "rentals", "returns", "net"]].copy()
            out["pred_rentals"], out["pred_returns"], out["pred_net"] = pred["rentals"], pred["returns"], pred["net"]
            for q, m in qmodels.items():
                out[f"pred_net_q{q}"] = m.predict(x[cols])
            out["base_net"] = te.te_net.fillna(0).to_numpy()
            out.astype({c: "float32" for c in out.columns if c.startswith(("pred_", "base_"))}) \
               .to_parquet(wm.MODELS / "window_fc_d1.parquet", index=False)
    notes = [f"A. 10월 시험 {len(te):,}행, 비 온 시간대 행 {rainy.sum():,} (그중 전날 예보가 놓친 행 {missed.sum():,})"]
    return rows, notes


def part_b(fc: dict[str, pd.DataFrame]) -> tuple[dict, list[str]]:
    train_end, valid_end, test_end = pd.Timestamp("2026-05-01"), pd.Timestamp("2026-06-01"), pd.Timestamp("2026-09-01")
    wm.TRAIN_END = train_end                       # 타깃 인코딩도 이 기간까지만 사용 (미래 정보 차단)
    df, cols = wm.add_features(wm.build_window_table())
    ok = df.is_outage == 0
    tr = df[ok & (df.date < train_end)]
    va = df[ok & (df.date >= train_end) & (df.date < valid_end)]
    te = df[ok & (df.date >= valid_end) & (df.date < test_end)]
    rainy = (te.precip >= RAIN_MM).to_numpy()
    te_d1 = with_weather(te, fc["d1"])
    missed = rainy & (te_d1.precip < RAIN_MM).to_numpy()
    no_w = [c for c in cols if c not in WEATHER_COLS]
    targets = ["rentals", "net"]

    def train(tr_x, va_x, use_cols, t):
        obj = "regression_l1" if t == "net" else "regression"
        p = {**FAST, "objective": obj, "metric": "l1"}
        dtr = lgb.Dataset(tr_x[use_cols], tr_x[t], categorical_feature=["st_cat"])
        dva = lgb.Dataset(va_x[use_cols], va_x[t], reference=dtr)
        return lgb.train(p, dtr, 5000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])

    def predict(m, x, use_cols, t):
        p = m.predict(x[use_cols])
        return p if t == "net" else np.clip(p, 0, None)

    rows, notes = {}, [f"B. 학습 ~2026-04, 반복 횟수 결정 2026-05, 시험 2026-06~08 {len(te):,}행, "
                       f"비 온 시간대 행 {rainy.sum():,} (그중 전날 예보가 놓친 행 {missed.sum():,})"]
    variants = {
        "obs_obs": (tr, va, te, cols),
        "none": (tr, va, te, no_w),
        "d1_d1": (with_weather(tr, fc["d1"]), with_weather(va, fc["d1"]), te_d1, cols),
    }
    obs_models = {}
    for name, (a, b, c, use) in variants.items():
        pred = {}
        for t in targets:
            t1 = time.time()
            m = train(a, b, use, t)
            pred[t] = predict(m, c, use, t)
            if name == "obs_obs":
                obs_models[t] = m
            notes.append(f"B {name} {t}: best_iter {m.best_iteration}, {time.time() - t1:.0f}s")
            print(notes[-1], flush=True)
        rows[name] = metrics(te, pred, rainy, missed)
        print("B", name, {k: round(v, 3) for k, v in rows[name].items()}, flush=True)
        if name == "obs_obs":   # 같은 모델에 전날 예보를 넣으면?
            pred = {t: predict(obs_models[t], te_d1, cols, t) for t in targets}
            rows["obs_d1"] = metrics(te, pred, rainy, missed)
            print("B obs_d1", {k: round(v, 3) for k, v in rows["obs_d1"].items()}, flush=True)
    return rows, notes


LABEL_A = {"obs": "관측 날씨 (지금까지 방식)", "d0": "당일 예보", "d1": "전날 예보 (운영 조건)", "d2": "이틀 전 예보"}
LABEL_B = {"obs_obs": "관측으로 학습 → 관측으로 시험", "obs_d1": "관측으로 학습 → 전날 예보로 시험",
           "none": "날씨 없이", "d1_d1": "전날 예보로 학습 → 전날 예보로 시험"}


def table(rows: dict, labels: dict, keys: list[str]) -> list[str]:
    keys = [k for k in keys if any(k in r for r in rows.values())]
    lines = ["| 조건 | " + " | ".join(keys) + " |", "|---" * (len(keys) + 1) + "|"]
    for name in labels:
        if name in rows:
            lines.append(f"| {labels[name]} | " + " | ".join(f"{rows[name].get(k, float('nan')):.3f}" for k in keys) + " |")
    return lines


def main() -> None:
    t0 = time.time()
    fc = {k: window_weather(P / f"weather_fc_{k}.parquet") for k in ("d0", "d1", "d2")}
    a, na = part_a(fc)
    b, nb = part_b(fc)
    (wm.MODELS / "results_weather.json").write_text(json.dumps({"A": a, "B": b}, ensure_ascii=False, indent=2), encoding="utf-8")
    keys = ["rentals_MAE", "net_MAE", "net_MAE_top5%", "rentals_MAE_rain", "net_MAE_rain",
            "rentals_MAE_missed", "net_MAE_missed", "q70_cover"]
    lines = [f"\n## E7 날씨 예보 실험 ({time.strftime('%Y-%m-%d %H:%M')})",
             "- _rain: 비 온 시간대(강수 1mm 이상)만, _missed: 비가 왔는데 전날 예보는 비가 없다고 한 시간대만",
             "", "### A. 10월, 기존 모델에 넣는 날씨만 바꿈", *na, "", *table(a, LABEL_A, keys),
             "", "### B. 2026년 여름(장마철) 별도 시험", *nb, "", *table(b, LABEL_B, keys), ""]
    with wm.DOCS.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"완료 {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
