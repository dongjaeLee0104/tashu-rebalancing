"""외부 데이터 수집: 대전 시간별 날씨(Open-Meteo 과거 API) + 한국 공휴일.

사용법: python src/fetch_external.py [시작일] [종료일]   (기본 2024-08-01 ~ 2026-10-31)
출력: data/processed/weather.parquet, data/processed/holidays.parquet
"""
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import holidays
import pandas as pd

OUT = Path("data/processed")
# 대전 둔산동 부근 (타슈 이용이 몰린 서구·유성구 중간)
LAT, LON = 36.35, 127.38
HOURLY = [
    "temperature_2m",
    "apparent_temperature",
    "precipitation",
    "rain",
    "snowfall",
    "relative_humidity_2m",
    "wind_speed_10m",
]


def fetch_weather(start: str, end: str) -> pd.DataFrame:
    q = urllib.parse.urlencode({
        "latitude": LAT, "longitude": LON,
        "start_date": start, "end_date": end,
        "hourly": ",".join(HOURLY),
        "timezone": "Asia/Seoul",
    })
    with urllib.request.urlopen(f"https://archive-api.open-meteo.com/v1/archive?{q}", timeout=60) as r:
        h = json.load(r)["hourly"]
    df = pd.DataFrame(h).rename(columns={
        "time": "ts", "temperature_2m": "temp", "apparent_temperature": "feels_like",
        "precipitation": "precip", "relative_humidity_2m": "humidity", "wind_speed_10m": "wind",
    })
    df["ts"] = pd.to_datetime(df["ts"])
    return df


def build_holidays(start: str, end: str) -> pd.DataFrame:
    years = range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1)
    kr = holidays.KR(years=years)
    df = pd.DataFrame(sorted(kr.items()), columns=["date", "holiday_name"])
    df["date"] = pd.to_datetime(df["date"])
    return df[(df.date >= start) & (df.date <= end)].reset_index(drop=True)


def main(start: str = "2024-08-01", end: str = "2026-10-31") -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    w = fetch_weather(start, end)
    w.to_parquet(OUT / "weather.parquet", index=False)
    print(f"weather: {len(w):,} hours, 결측 {int(w.isna().sum().sum())}개 → {OUT / 'weather.parquet'}")
    hol = build_holidays(start, end)
    hol.to_parquet(OUT / "holidays.parquet", index=False)
    print(f"holidays: {len(hol)}일 → {OUT / 'holidays.parquet'}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
