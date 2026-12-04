"""기상청 단기예보 (공공데이터포털 '기상청_단기예보 조회서비스') → 모델 입력 형식.

모델은 Open-Meteo 형식(기온 ℃, 체감온도 ℃, 강수 mm, 적설 cm, 습도 %, 풍속 km/h)으로 학습했으므로
기상청 값을 같은 단위로 바꾼다.
  - 체감온도: 기상청 단기예보에 없음 → 기온·습도·풍속으로 계산 (Steadman 식, Open-Meteo와 같은 방식)
  - 풍속: m/s → km/h
  - 강수(PCP)·적설(SNO): '강수없음', '1mm 미만', '30.0~50.0mm' 같은 글자 → 숫자

키: backend/.env 의 KMA_API_KEY. 포털에서 복사한 '인코딩된' 키도 그대로 넣으면 된다 (여기서 한 번 풀어서 사용).
"""
from __future__ import annotations

import json
import math
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd

from .config import KMA_API_KEY

URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
KST = timezone(timedelta(hours=9))
BASE_HOURS = [2, 5, 8, 11, 14, 17, 20, 23]   # 하루 8번 발표, 발표 약 10분 뒤부터 제공
LAT, LON = 36.35, 127.38                      # 학습 데이터 날씨와 같은 지점 (둔산동 부근)
WINDOWS = {"am": (6, 10), "day": (10, 16), "pm": (16, 20)}
CACHE_SEC = 20 * 60

_cache: dict[str, tuple[float, dict]] = {}


class KmaError(RuntimeError):
    pass


def latlon_to_grid(lat: float, lon: float) -> tuple[int, int]:
    """위도·경도 → 기상청 격자 번호 (기상청 제공 람베르트 정각원추도법 변환)."""
    re_, grid = 6371.00877, 5.0
    slat1, slat2, olon, olat, xo, yo = 30.0, 60.0, 126.0, 38.0, 43, 136
    d = math.pi / 180.0
    re_g = re_ / grid
    s1, s2, ol, oa = slat1 * d, slat2 * d, olon * d, olat * d
    sn = math.log(math.cos(s1) / math.cos(s2)) / math.log(math.tan(math.pi * 0.25 + s2 * 0.5) / math.tan(math.pi * 0.25 + s1 * 0.5))
    sf = math.tan(math.pi * 0.25 + s1 * 0.5) ** sn * math.cos(s1) / sn
    ro = re_g * sf / math.tan(math.pi * 0.25 + oa * 0.5) ** sn
    ra = re_g * sf / math.tan(math.pi * 0.25 + lat * d * 0.5) ** sn
    theta = lon * d - ol
    theta = (theta + math.pi) % (2 * math.pi) - math.pi
    theta *= sn
    return int(ra * math.sin(theta) + xo + 0.5), int(ro - ra * math.cos(theta) + yo + 0.5)


def latest_base(now: datetime | None = None) -> datetime:
    """지금 받을 수 있는 가장 최근 발표 시각 (발표 15분 뒤부터 사용)."""
    now = (now or datetime.now(KST)) - timedelta(minutes=15)
    for h in reversed(BASE_HOURS):
        if now.hour >= h:
            return now.replace(hour=h, minute=0, second=0, microsecond=0)
    prev = now - timedelta(days=1)
    return prev.replace(hour=23, minute=0, second=0, microsecond=0)


def parse_amount(v: str, none_words: tuple[str, ...]) -> float:
    """'강수없음' → 0, '1mm 미만' → 0.5, '30.0~50.0mm' → 40, '50.0mm 이상' → 50, '2.5' → 2.5"""
    v = str(v).strip()
    if not v or v in none_words or v == "-":
        return 0.0
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    if not nums:
        return 0.0
    if "미만" in v:
        return nums[0] / 2
    if "~" in v and len(nums) >= 2:
        return (nums[0] + nums[1]) / 2
    return nums[0]


def apparent_temp(temp: float, rh: float, wind_ms: float) -> float:
    e = rh / 100 * 6.105 * math.exp(17.27 * temp / (237.7 + temp))
    return temp + 0.33 * e - 0.70 * wind_ms - 4.00


def to_hourly(items: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(items)
    df["ts"] = pd.to_datetime(df.fcstDate + df.fcstTime, format="%Y%m%d%H%M")
    w = df.pivot_table(index="ts", columns="category", values="fcstValue", aggfunc="first")
    out = pd.DataFrame(index=w.index)
    out["temp"] = pd.to_numeric(w.get("TMP"), errors="coerce")
    out["humidity"] = pd.to_numeric(w.get("REH"), errors="coerce")
    wind_ms = pd.to_numeric(w.get("WSD"), errors="coerce")
    out["wind"] = wind_ms * 3.6
    out["precip"] = w.get("PCP", pd.Series(index=w.index, dtype=object)).map(lambda v: parse_amount(v, ("강수없음",)))
    out["snowfall"] = w.get("SNO", pd.Series(index=w.index, dtype=object)).map(lambda v: parse_amount(v, ("적설없음",)))
    out["pop"] = pd.to_numeric(w.get("POP"), errors="coerce")
    out["feels_like"] = [apparent_temp(t, h, s) if pd.notna(t) and pd.notna(h) and pd.notna(s) else math.nan
                         for t, h, s in zip(out.temp, out.humidity, wind_ms)]
    out = out.dropna(subset=["temp"]).reset_index()
    return out[["ts", "temp", "feels_like", "precip", "snowfall", "humidity", "wind", "pop"]]


def to_windows(hourly: pd.DataFrame) -> pd.DataFrame:
    """모델과 같은 방식으로 시간대별 집계 (시간대 전체가 예보에 있는 경우만).
    단, 첫날(오늘) 이미 진행 중인 시간대는 남은 시간만 있어도 쓴다: 강수·적설 합은 시간 비율로 늘린다.
    (오늘 남은 흐름을 예측해야 내일 시간대 시작 때 재고를 예상할 수 있다, app/projection.py)"""
    h = hourly.copy()
    h["date"] = h.ts.dt.normalize()
    first = h.date.min()
    rows = []
    for (date, ), g in h.groupby(["date"]):
        for win, (s, e) in WINDOWS.items():
            x = g[(g.ts.dt.hour >= s) & (g.ts.dt.hour < e)]
            scale = 1.0
            if len(x) < e - s:
                rest = x.ts.dt.hour.min() if len(x) else e
                if not (date == first and len(x) and len(x) == e - rest):   # 오늘 진행 중이고 남은 시간이 다 있을 때만
                    continue
                scale = (e - s) / len(x)
            rows.append({"date": date.date().isoformat(), "window": win,
                         "temp": x.temp.mean(), "feels_like": x.feels_like.mean(), "precip": x.precip.sum() * scale,
                         "precip_max": x.precip.max(), "snowfall": x.snowfall.sum() * scale, "humidity": x.humidity.mean(),
                         "wind": x.wind.mean(), "pop_max": x["pop"].max()})
    return pd.DataFrame(rows)


def _request(base: datetime, nx: int, ny: int) -> list[dict]:
    if not KMA_API_KEY:
        raise KmaError("KMA_API_KEY 가 설정되지 않았습니다 (backend/.env)")
    q = urllib.parse.urlencode({
        "serviceKey": urllib.parse.unquote(KMA_API_KEY),   # 인코딩된 키 → 원래 값 → urlencode가 다시 한 번만 인코딩
        "pageNo": 1, "numOfRows": 1500, "dataType": "JSON",
        "base_date": base.strftime("%Y%m%d"), "base_time": base.strftime("%H00"), "nx": nx, "ny": ny,
    })
    try:
        with urllib.request.urlopen(f"{URL}?{q}", timeout=15) as r:
            raw = r.read().decode("utf-8")
    except Exception as e:  # 키가 노출되지 않도록 주소는 남기지 않는다
        raise KmaError(f"기상청 API 호출 실패: {type(e).__name__}") from None
    try:
        body = json.loads(raw)["response"]
    except (ValueError, KeyError):
        raise KmaError("기상청 API 응답 형식 오류 (키가 아직 활성화되지 않았거나 잘못되었을 수 있음)") from None
    code = body["header"]["resultCode"]
    if code != "00":
        raise KmaError(f"기상청 API 오류 {code}: {body['header'].get('resultMsg', '')}")
    return body["body"]["items"]["item"]


def forecast(now: datetime | None = None) -> dict:
    """가장 최근 단기예보 (약 3일치). 같은 발표 시각이면 20분 동안 캐시."""
    nx, ny = latlon_to_grid(LAT, LON)
    base = latest_base(now)
    key = f"{base:%Y%m%d%H}"
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SEC:
        return hit[1]
    try:
        items = _request(base, nx, ny)
    except KmaError:
        base = base - timedelta(hours=3)        # 발표 직후 아직 안 올라온 경우 이전 발표로
        items = _request(base, nx, ny)
    hourly = to_hourly(items)
    num = hourly.select_dtypes("number").columns
    hourly[num] = hourly[num].round(2)
    res = {
        "source": "기상청 단기예보",
        "base_time": base.strftime("%Y-%m-%d %H:%M"),
        "grid": {"nx": nx, "ny": ny},
        "hours": [{**r, "ts": r["ts"].isoformat()} for r in hourly.to_dict("records")],
        "windows": to_windows(hourly).round(2).to_dict("records"),
    }
    _cache[key] = (time.time(), res)
    return res
