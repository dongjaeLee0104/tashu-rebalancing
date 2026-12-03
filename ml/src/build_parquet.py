"""월별 타슈 대여이력 CSV를 영문 컬럼의 단일 Parquet으로 변환.

사용법: python src/build_parquet.py            (data/raw/tashu_*.csv → data/processed/trips.parquet)
주의: 원본의 X좌표는 위도, Y좌표는 경도이다.
"""
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")
OUT = Path("data/processed/trips.parquet")

COLS = {
    "자전거번호": "bike_id",
    "대여일시": "rent_at",
    "대여_대여소ID": "rent_st",
    "대여_대여소명": "rent_st_name",
    "대여_X좌표": "rent_lat",
    "대여_Y좌표": "rent_lon",
    "대여_구": "rent_gu",
    "대여_동": "rent_dong",
    "반납일시": "return_at",
    "반납_대여소ID": "return_st",
    "반납_대여소명": "return_st_name",
    "반납_X좌표": "return_lat",
    "반납_Y좌표": "return_lon",
    "반납_구": "return_gu",
    "반납_동": "return_dong",
    "이용시간(분)": "minutes",
    "이용거리(km)": "km",
}
CATS = ["bike_id", "rent_st", "rent_st_name", "rent_gu", "rent_dong",
        "return_st", "return_st_name", "return_gu", "return_dong"]


def detect_encoding(path: Path) -> str:
    """월마다 인코딩이 다르다 (UTF-8 BOM / UTF-8 / CP949 혼재)."""
    with open(path, "rb") as f:
        head = f.read(4096)
    if head.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        head[:4000].decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp949"


def load_month(path: Path) -> pd.DataFrame:
    enc = detect_encoding(path)
    df = pd.read_csv(path, encoding=enc, encoding_errors="replace", usecols=list(COLS), low_memory=False)
    df = df.rename(columns=COLS)
    for c in ("rent_at", "return_at"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    for c in ("rent_lat", "rent_lon", "return_lat", "return_lon", "minutes", "km"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float32")
    return df


def main() -> None:
    files = sorted(RAW.glob("tashu_*.csv"))
    if not files:
        raise SystemExit("data/raw/tashu_*.csv 가 없습니다")
    parts = []
    for f in files:
        df = load_month(f)
        print(f"{f.name}: {len(df):,} rows")
        parts.append(df)
    df = pd.concat(parts, ignore_index=True)
    # 서로 다른 배포본을 합치므로 같은 이용 기록이 겹칠 수 있다
    before = len(df)
    df = df.drop_duplicates(subset=["bike_id", "rent_at", "rent_st"]).sort_values("rent_at", kind="stable")
    print(f"중복 제거: {before - len(df):,}건")
    for c in CATS:
        df[c] = df[c].astype("category")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT, index=False)
    print(f"→ {OUT} ({len(df):,} rows, {OUT.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
