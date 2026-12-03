"""과거 '예보' 날씨 수집 (Open-Meteo). 실제 운영처럼 '그때 나와 있던 예보'로 모델을 시험하기 위함.

  d0 : 당일 단기 예보 (Historical Forecast API: 매 예보의 첫 몇 시간을 이어 붙인 값 → 몇 시간 전 예보)
  d1 : 하루 전에 나온 예보 (Previous Runs API: *_previous_day1 → 약 24시간 전 예보, '전날 계획'과 같은 조건)
  d2 : 이틀 전에 나온 예보

관측값(weather.parquet)과 같은 컬럼 이름으로 저장한다.

사용법: python src/fetch_forecast.py [시작일] [종료일]   (기본 2024-08-01 ~ 2026-10-31)
출력: data/processed/weather_fc_d0.parquet, weather_fc_d1.parquet, weather_fc_d2.parquet
"""
import json
import sys
import time
import urllib.parse
import urllib.request

import pandas as pd

from fetch_external import HOURLY, LAT, LON, OUT

RENAME = {"temperature_2m": "temp", "apparent_temperature": "feels_like", "precipitation": "precip",
          "relative_humidity_2m": "humidity", "wind_speed_10m": "wind"}


def _get(url: str, params: dict) -> dict:
    q = urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=120) as r:
                return json.load(r)["hourly"]
        except Exception as e:  # 일시적인 오류는 다시 시도
            if attempt == 3:
                raise
            print(f"  재시도 ({e})", flush=True)
            time.sleep(5 * (attempt + 1))


def fetch(lead: int, start: str, end: str) -> pd.DataFrame:
    parts = []
    # 한 번에 너무 긴 기간을 요청하지 않도록 6개월씩 나눠 받는다
    for s in pd.date_range(start, end, freq="6MS").union([pd.Timestamp(start)]):
        e = min(s + pd.DateOffset(months=6) - pd.Timedelta(days=1), pd.Timestamp(end))
        base = {"latitude": LAT, "longitude": LON, "timezone": "Asia/Seoul",
                "start_date": s.date().isoformat(), "end_date": e.date().isoformat()}
        if lead == 0:
            h = _get("https://historical-forecast-api.open-meteo.com/v1/forecast", {**base, "hourly": ",".join(HOURLY)})
            df = pd.DataFrame(h)
        else:
            sfx = f"_previous_day{lead}"
            h = _get("https://previous-runs-api.open-meteo.com/v1/forecast",
                     {**base, "hourly": ",".join(v + sfx for v in HOURLY)})
            df = pd.DataFrame(h).rename(columns=lambda c: c.removesuffix(sfx))
        parts.append(df)
    df = pd.concat(parts).rename(columns={"time": "ts", **RENAME})
    df["ts"] = pd.to_datetime(df["ts"])
    return df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def main(start: str = "2024-08-01", end: str = "2026-10-31") -> None:
    for lead in (0, 1, 2):
        df = fetch(lead, start, end)
        path = OUT / f"weather_fc_d{lead}.parquet"
        df.to_parquet(path, index=False)
        print(f"d{lead}: {len(df):,}시간, 결측 {df.drop(columns='ts').isna().any(axis=1).sum():,}시간 → {path}", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])
