"""베이스라인 + LightGBM 학습·평가.

사용법:
  python src/train.py --version v1 --objectives poisson,tweedie,l2   (E0~E2)
  python src/train.py --version v2 --objectives l2 --net --refit      (E1b)
옵션
  --net    : 순유출(대여−반납)을 직접 예측하는 모델도 학습해 비교
  --refit  : 9월로 반복 횟수를 정한 뒤, 9월까지 포함해 다시 학습하고 10월 평가
결과: models/results_<tag>.json, ../docs/experiments.md 에 표 추가
"""
import argparse
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from features import TARGETS, build, split
from metrics import evaluate

MODELS = Path("models")
DOCS = Path("../docs/experiments.md")

PARAMS = {
    "learning_rate": 0.05,
    "num_leaves": 255,
    "min_data_in_leaf": 200,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "max_cat_to_onehot": 4,
    "cat_smooth": 20,
    "verbose": -1,
    "num_threads": 16,
}


def baselines(te: pd.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    return {
        "E0a 지난주 같은 시간": (te.rentals_lag168.fillna(0).to_numpy(), te.returns_lag168.fillna(0).to_numpy()),
        "E0b 최근 4주 같은 시간 평균": (te.rentals_samehour_4w.fillna(te.te_rentals).fillna(0).to_numpy(),
                                te.returns_samehour_4w.fillna(te.te_returns).fillna(0).to_numpy()),
        "E0c 대여소×휴일×시간 평균": (te.te_rentals.fillna(0).to_numpy(), te.te_returns.fillna(0).to_numpy()),
    }


def fit(tr, va, cols, y_tr, y_va, objective, rounds=None):
    params = {**PARAMS, "objective": objective}
    if objective == "tweedie":
        params["tweedie_variance_power"] = 1.2
    dtr = lgb.Dataset(tr[cols], y_tr, categorical_feature=["st"], free_raw_data=True)
    if rounds is not None:  # 재학습: 반복 횟수 고정
        return lgb.train(params, dtr, rounds)
    dva = lgb.Dataset(va[cols], y_va, reference=dtr)
    return lgb.train(params, dtr, 5000, valid_sets=[dva],
                     callbacks=[lgb.early_stopping(100, verbose=False)],
                     feval=lambda p, d: ("mae", float(np.mean(np.abs(p - d.get_label()))), False))


def write_md(title: str, rows: dict[str, dict], meta: dict) -> None:
    keys = list(next(iter(rows.values())).keys())
    lines = [f"\n## {title} ({time.strftime('%Y-%m-%d %H:%M')})",
             f"- 학습 {meta['n_train']:,}행 ({meta['train_range']}) / 검증 9월 {meta['n_valid']:,}행 / 테스트 10월 {meta['n_test']:,}행 | 피처 {meta['n_feat']}개",
             "", "| 모델 | " + " | ".join(keys) + " |", "|---" * (len(keys) + 1) + "|"]
    for name, r in rows.items():
        lines.append(f"| {name} | " + " | ".join("-" if r.get(k) is None else f"{r[k]:.4f}" for k in keys) + " |")
    if meta.get("notes"):
        lines += [""] + [f"- {n}" for n in meta["notes"]]
    if not DOCS.exists():
        DOCS.write_text("# 실험 기록\n", encoding="utf-8")
    with DOCS.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="day_ahead")
    ap.add_argument("--version", default="v2")
    ap.add_argument("--objectives", default="l2")
    ap.add_argument("--net", action="store_true")
    ap.add_argument("--refit", action="store_true")
    ap.add_argument("--title", default=None)
    ap.add_argument("--no-baselines", action="store_true")
    args = ap.parse_args()
    MODELS.mkdir(exist_ok=True)
    tag = f"{args.mode}_{args.version}"

    t0 = time.time()
    df, cols = build(args.mode, args.version)
    tr, va, te = split(df)
    del df
    print(f"[{tag}] 피처 {len(cols)}개 | train {len(tr):,} valid {len(va):,} test {len(te):,} | {time.time() - t0:.0f}s", flush=True)

    top_st = set(tr.groupby("st", observed=True).rentals.sum().nlargest(100).index.astype(str))
    rows: dict[str, dict] = {}
    if not args.no_baselines:
        rows.update({name: evaluate(te, r, b, top_st) for name, (r, b) in baselines(te).items()})
    notes = []

    def log(msg):
        notes.append(msg)
        print(msg, flush=True)

    for obj in args.objectives.split(","):
        preds = {}
        for target in TARGETS:
            t1 = time.time()
            m = fit(tr, va, cols, tr[target], va[target], obj)
            best = m.best_iteration
            if args.refit:
                trva = pd.concat([tr, va])
                m = fit(trva, None, cols, trva[target], None, obj, rounds=int(best * 1.1))
                del trva
            preds[target] = np.clip(m.predict(te[cols]), 0, None)
            m.save_model(str(MODELS / f"lgb_{tag}_{obj}_{target}.txt"))
            log(f"{obj} / {target}: best_iter {best}{' → 9월 포함 재학습' if args.refit else ''}, {time.time() - t1:.0f}s")
            imp = pd.Series(m.feature_importance("gain"), index=cols).sort_values(ascending=False)
            imp.to_csv(MODELS / f"importance_{tag}_{obj}_{target}.csv")
        name = f"LightGBM {args.version} ({obj}{', 9월 포함 재학습' if args.refit else ''})"
        rows[name] = evaluate(te, preds["rentals"], preds["returns"], top_st)
        print(name, {k: round(v, 4) for k, v in rows[name].items()}, flush=True)

        if args.net and obj == "l2":
            t1 = time.time()
            y_tr, y_va = tr.rentals - tr.returns, va.rentals - va.returns
            m = fit(tr, va, cols, y_tr, y_va, "l2")
            best = m.best_iteration
            if args.refit:
                trva = pd.concat([tr, va])
                m = fit(trva, None, cols, trva.rentals - trva.returns, None, "l2", rounds=int(best * 1.1))
                del trva
            net = m.predict(te[cols])
            m.save_model(str(MODELS / f"lgb_{tag}_net.txt"))
            log(f"net 직접 예측: best_iter {best}, {time.time() - t1:.0f}s")
            # 대여·반납은 위 모델 그대로, 순유출 관련 지표만 직접 모델로 교체
            r = evaluate(te, preds["rentals"], preds["rentals"] - net, top_st)
            rows[f"{name} + 순유출 직접 예측"] = {k: (v if k.startswith("net") else None) for k, v in r.items()}
            print("net direct", {k: round(v, 4) for k, v in r.items() if k.startswith("net")}, flush=True)

    (MODELS / f"results_{tag}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    title = args.title or f"{tag} ({args.objectives})"
    write_md(title, rows, {"n_train": len(tr), "n_valid": len(va), "n_test": len(te), "n_feat": len(cols),
                           "train_range": f"{tr.ts.min():%Y-%m} ~ {tr.ts.max():%Y-%m}", "notes": notes})
    print(f"완료 {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
