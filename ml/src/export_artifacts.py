"""학습된 모델로 테스트 기간(2026-10) 예측을 만들어 backend/artifacts 로 내보낸다.

백엔드는 1GB가 넘는 학습 데이터 없이 이 작은 파일들만으로 동작한다.
사용법: python src/export_artifacts.py [--version v2]
출력 (backend/artifacts/)
  stations.parquet   대여소 목록 (테스트 기간에 운영된 곳)
  forecasts.parquet  대여소×시간 예측값 + 실제값
  weather.parquet    테스트 기간 시간별 날씨
  meta.json          모델 정보·기간·성능
"""
import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from features import P, VALID_END, build, split

OUT = Path("../backend/artifacts")
MODELS = Path("models")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v2")
    args = ap.parse_args()
    tag = f"day_ahead_{args.version}"
    OUT.mkdir(parents=True, exist_ok=True)

    df, cols = build("day_ahead", args.version)
    _, _, te = split(df)
    del df
    te = te.copy()
    m_r = lgb.Booster(model_file=str(MODELS / f"lgb_{tag}_l2_rentals.txt"))
    m_b = lgb.Booster(model_file=str(MODELS / f"lgb_{tag}_l2_returns.txt"))
    m_n = lgb.Booster(model_file=str(MODELS / f"lgb_{tag}_net.txt"))
    te["pred_rentals"] = np.clip(m_r.predict(te[cols]), 0, None).astype("float32")
    te["pred_returns"] = np.clip(m_b.predict(te[cols]), 0, None).astype("float32")
    te["pred_net"] = m_n.predict(te[cols]).astype("float32")

    # 비교용: 평균 방식(대여소×휴일×시간 평균) 예측 — 재배치 효과를 "AI vs 단순 평균"으로 비교할 때 사용
    te["base_rentals"] = te.te_rentals.fillna(0).astype("float32")
    te["base_returns"] = te.te_returns.fillna(0).astype("float32")
    fc = te[["st", "ts", "rentals", "returns", "pred_rentals", "pred_returns", "pred_net",
             "base_rentals", "base_returns"]].copy()
    fc["st"] = fc.st.astype(str)
    fc.to_parquet(OUT / "forecasts.parquet", index=False)

    st = pd.read_parquet(P / "stations.parquet")
    st = st[st.st.isin(fc.st.unique())][["st", "name", "lat", "lon", "gu", "dong"]]
    st.to_parquet(OUT / "stations.parquet", index=False)

    w = pd.read_parquet(P / "weather.parquet")
    w = w[(w.ts >= fc.ts.min().normalize()) & (w.ts <= fc.ts.max())]
    w.to_parquet(OUT / "weather.parquet", index=False)

    results = json.loads((MODELS / f"results_{tag}.json").read_text(encoding="utf-8"))
    best = next(v for k, v in results.items() if k.startswith("LightGBM") and "직접" not in k)
    meta = {
        "model": {"name": f"LightGBM {args.version}", "trained_until": (VALID_END - pd.Timedelta(days=1)).date().isoformat(),
                  "test_period": f"{fc.ts.min():%Y-%m}", "hourly_metrics": best},
        "dates": {"min": f"{fc.ts.min():%Y-%m-%d}", "max": f"{fc.ts.max():%Y-%m-%d}"},
    }
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in sorted(OUT.iterdir()):
        print(f"{f.name}: {f.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
