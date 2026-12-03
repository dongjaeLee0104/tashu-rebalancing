"""실시간 모드용 파일 내보내기 → backend/artifacts/live/

  models/        live_rentals.txt, live_returns.txt, live_net.txt, live_net_q70.txt (live_model.py 가 학습)
  features.json  모델 입력 순서
  history.parquet 대여소×날짜×시간대 대여·반납 기록 (공개 데이터 끝까지) → 백엔드가 그날 피처를 계산
  te.parquet     대여소×시간대×휴일 평균 (학습 기간)
  stations.parquet 위치·구 번호 (학습 때와 같은 번호)
  meta.json      기록 끝 날짜, 모델 이름

사용법: python src/export_live.py   (live_model.py 다음에 실행)
"""
import json
import shutil

import pandas as pd

import window_model as wm
from features import P, TRAIN_END

OUT = wm.OUT / "live"


def main() -> None:
    (OUT / "models").mkdir(parents=True, exist_ok=True)
    for name in ("live_rentals", "live_returns", "live_net", "live_net_q70"):
        shutil.copy(wm.MODELS / f"{name}.txt", OUT / "models" / f"{name}.txt")
    shutil.copy(wm.MODELS / "live_features.json", OUT / "features.json")

    df = wm.build_window_table()
    hist = df[["st", "date", "window", "rentals", "returns", "net", "is_outage", "dow", "is_offday"]].copy()
    hist = hist.astype({"rentals": "int16", "returns": "int16", "net": "int16", "is_outage": "int8", "dow": "int8", "is_offday": "int8"})
    hist.to_parquet(OUT / "history.parquet", index=False)

    tr = df[(df.date < TRAIN_END) & (df.is_outage == 0)]
    te = tr.groupby(["st", "window", "is_offday"])[wm.TARGETS].mean().add_prefix("te_").reset_index()
    te.to_parquet(OUT / "te.parquet", index=False)

    st = pd.read_parquet(P / "stations.parquet")[["st", "lat", "lon", "gu"]]
    st["gu"] = st.gu.astype("category").cat.codes.astype("int8")
    st.to_parquet(OUT / "stations.parquet", index=False)

    data_end = hist[hist.is_outage == 0].date.max()
    meta = {"model": "LightGBM 실시간용 시간대 모델 + 분위수(70%)", "data_until": data_end.date().isoformat(),
            "trained_until": "2026-09-30"}
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"내보내기 완료 → {OUT} ({size:.1f}MB), 기록 끝 {meta['data_until']}, history {len(hist):,}행")


if __name__ == "__main__":
    main()
