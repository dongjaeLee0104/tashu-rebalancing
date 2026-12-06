"""실시간 모드: 날씨 예보 + 실시간용 모델로 오늘·내일·모레 시간대별 예측.

ml/src/live_model.py 의 피처 계산을 예측할 날짜에 대해서만 다시 구현한다 (학습과 같은 값이 나오는지
tests/test_live.py 에서 10월 예측으로 확인).

이용 기록: 공개 데이터 끝(artifacts/live/meta.json 의 data_until)까지. 규칙은 '전전달 말까지' 이고,
         기록이 그보다 더 오래됐으면 있는 데까지 쓴다 (gap_days 가 커짐).
날씨: 기상청 단기예보 (키가 없거나 오류면 Open-Meteo 예보로 대신)
재고: 타슈 Open API 연결 전이라 rebalance 쪽에서 가정값 사용
"""
from __future__ import annotations

import json
from datetime import datetime
import threading
import time
import warnings
import urllib.parse
import urllib.request
from dataclasses import dataclass
from functools import lru_cache

import holidays
import lightgbm as lgb
import numpy as np
import pandas as pd

from .projection import remaining_frac
from . import kma
from .config import ARTIFACTS_DIR

LIVE_DIR = ARTIFACTS_DIR / "live"
T = ["rentals", "returns", "net"]
WINDOWS = kma.WINDOWS
WEATHER_COLS = ["temp", "feels_like", "precip", "precip_max", "snowfall", "humidity", "wind"]
CACHE_SEC = 20 * 60


@dataclass
class LiveStore:
    models: dict[str, lgb.Booster]
    cols: list[str]
    hist: pd.DataFrame        # 장애일 값은 NaN
    te: pd.DataFrame
    stations: pd.DataFrame
    meta: dict
    city: pd.DataFrame        # 날짜 × 시간대 도시 전체 대여 합계


def available() -> bool:
    return (LIVE_DIR / "meta.json").exists()


@lru_cache(maxsize=1)
def get_live() -> LiveStore:
    models = {name: lgb.Booster(model_file=str(LIVE_DIR / "models" / f"live_{name}.txt"))
              for name in ("rentals", "returns", "net", "net_q70")}
    cols = json.loads((LIVE_DIR / "features.json").read_text(encoding="utf-8"))
    hist = pd.read_parquet(LIVE_DIR / "history.parquet")
    hist[T] = hist[T].astype("float32")
    hist.loc[hist.is_outage.eq(1).to_numpy(), T] = np.nan
    city = hist.groupby(["date", "window"]).rentals.sum(min_count=1).unstack()
    city = city.reindex(pd.date_range(city.index.min(), city.index.max(), freq="D"))
    return LiveStore(models=models, cols=cols, hist=hist, te=pd.read_parquet(LIVE_DIR / "te.parquet"),
                     stations=pd.read_parquet(LIVE_DIR / "stations.parquet"),
                     meta=json.loads((LIVE_DIR / "meta.json").read_text(encoding="utf-8")), city=city)


def data_until() -> pd.Timestamp:
    return pd.Timestamp(get_live().meta["data_until"])


def cutoff_for(date: pd.Timestamp) -> pd.Timestamp:
    rule = (date.to_period("M") - 1).start_time
    return min(rule, data_until() + pd.Timedelta(days=1))


def _mean(h: pd.DataFrame, start, end, by: list[str], prefix: str) -> pd.DataFrame:
    x = h[(h.date >= start) & (h.date < end)]
    return x.groupby(by, observed=True)[T].mean().add_prefix(prefix).reset_index()


def build_features(dates: list[pd.Timestamp], weather: pd.DataFrame) -> pd.DataFrame:
    """dates × 시간대 × 대여소 행을 만들고 학습 때와 같은 피처를 계산한다.
    weather: date, window, temp, feels_like, precip, precip_max, snowfall, humidity, wind
    """
    s = get_live()
    h = s.hist
    # 최근 60일 안에 기록이 있는 대여소만 (없어진 대여소 제외)
    recent = h[h.date > data_until() - pd.Timedelta(days=60)].st.unique()
    sts = s.stations.st[s.stations.st.isin(recent)].to_numpy()
    kr = holidays.KR(years=sorted({d.year for d in dates}))
    rows = []
    for d in dates:
        dow = d.dayofweek
        hol = int(d.date() in kr)
        for w in WINDOWS:
            rows.append(pd.DataFrame({"st": sts, "date": d, "window": w, "dow": dow, "month": d.month,
                                      "is_holiday": hol, "is_offday": int(dow >= 5 or hol)}))
    df = pd.concat(rows, ignore_index=True)
    df["cutoff"] = df.date.map(cutoff_for)
    sw = ["st", "window"]

    parts = []
    for c, g in df.groupby("cutoff"):
        day = pd.Timedelta(days=1)
        g = g.merge(_mean(h, c - 28 * day, c, sw, "r28_"), on=sw, how="left")
        g = g.merge(_mean(h, c - 91 * day, c, sw, "r91_"), on=sw, how="left")
        g = g.merge(_mean(h, c - 56 * day, c, sw + ["dow"], "rdow_"), on=sw + ["dow"], how="left")
        g = g.merge(_mean(h, c - 56 * day, c, sw + ["is_offday"], "rday_"), on=sw + ["is_offday"], how="left")
        g = g.merge(_mean(h, c - (28 + 364) * day, c - 364 * day, sw, "ly28_"), on=sw, how="left")
        x = h[(h.date >= c - 56 * day) & (h.date < c)]
        g = g.merge(x.groupby(sw, observed=True).rentals.std().rename("rstd_rentals").reset_index(), on=sw, how="left")
        city = s.city
        now = city[(city.index >= c - 28 * day) & (city.index < c)].mean()
        ly = city[(city.index >= c - (28 + 364) * day) & (city.index < c - 364 * day)].mean()
        g["city_r28"] = g.window.map(now)
        g["city_yoy"] = g.window.map((now / ly).where(ly > 0))
        parts.append(g)
    df = pd.concat(parts, ignore_index=True)

    idx = pd.MultiIndex.from_frame(h[["st", "window", "date"]])
    for t in T:
        ser = pd.Series(h[t].to_numpy(), index=idx)

        def lag(n: int) -> np.ndarray:
            return ser.reindex(pd.MultiIndex.from_arrays([df.st, df.window, df.date - pd.Timedelta(days=n)])).to_numpy()

        df[f"ly_{t}"] = lag(364)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)   # 세 값이 모두 없으면 NaN
            df[f"ly_dow_{t}"] = np.nanmean(np.stack([lag(357), lag(364), lag(371)]), axis=0)
        df[f"st_yoy_{t}"] = (df[f"r28_{t}"] + 0.5) / (df[f"ly28_{t}"] + 0.5)

    cly = s.city.rolling(15, center=True, min_periods=5).mean()
    cly.index = cly.index + pd.Timedelta(days=364)
    cly = cly.stack().rename("city_ly").reset_index().rename(columns={"level_0": "date"})
    df = df.merge(cly, on=["date", "window"], how="left")
    df["city_expect"] = df.city_ly * df.city_yoy
    df["gap_days"] = (df.date - df.cutoff).dt.days

    df = df.merge(s.te, on=["st", "window", "is_offday"], how="left")
    df = df.merge(s.stations, on="st", how="left")
    df = df.merge(weather[["date", "window", *WEATHER_COLS]], on=["date", "window"], how="left")
    df["window_id"] = df.window.map({"am": 0, "day": 1, "pm": 2})
    df["st_cat"] = df.st.astype("category")
    num = [c for c in s.cols if c != "st_cat"]
    df[num] = df[num].astype("float32")
    return df


def predict(df: pd.DataFrame) -> pd.DataFrame:
    s = get_live()
    x = df[s.cols]
    out = df[["st", "date", "window"]].copy()
    out["pred_rentals"] = np.clip(s.models["rentals"].predict(x), 0, None)
    out["pred_returns"] = np.clip(s.models["returns"].predict(x), 0, None)
    out["pred_net"] = s.models["net"].predict(x)
    out["pred_net_q70"] = s.models["net_q70"].predict(x)
    return out


# ---- 날씨 예보 ----
def _open_meteo_windows() -> dict:
    """기상청을 쓸 수 없을 때 대신 쓰는 Open-Meteo 예보 (키 불필요)."""
    q = urllib.parse.urlencode({
        "latitude": kma.LAT, "longitude": kma.LON, "timezone": "Asia/Seoul", "forecast_days": 4,
        "hourly": "temperature_2m,apparent_temperature,precipitation,snowfall,relative_humidity_2m,wind_speed_10m,precipitation_probability",
    })
    with urllib.request.urlopen(f"https://api.open-meteo.com/v1/forecast?{q}", timeout=15) as r:
        h = json.load(r)["hourly"]
    hourly = pd.DataFrame(h).rename(columns={
        "time": "ts", "temperature_2m": "temp", "apparent_temperature": "feels_like", "precipitation": "precip",
        "relative_humidity_2m": "humidity", "wind_speed_10m": "wind", "precipitation_probability": "pop"})
    hourly["ts"] = pd.to_datetime(hourly.ts)
    return {"source": "Open-Meteo 예보 (기상청 대체)", "base_time": time.strftime("%Y-%m-%d %H:%M"),
            "windows": kma.to_windows(hourly).round(2).to_dict("records")}


def weather_forecast() -> dict:
    try:
        f = kma.forecast()
        return {"source": f["source"], "base_time": f["base_time"], "windows": f["windows"]}
    except kma.KmaError:
        return _open_meteo_windows()


_cache: dict[str, tuple[float, dict]] = {}


def _compute() -> dict:
    wf = weather_forecast()
    weather = pd.DataFrame(wf["windows"])
    weather["date"] = pd.to_datetime(weather.date)
    dates = sorted(weather.date.unique())
    pred = predict(build_features([pd.Timestamp(d) for d in dates], weather))
    return {"weather": wf, "weather_df": weather, "pred": pred,
            "slots": weather[["date", "window"]].assign(date=weather.date.dt.date.astype(str)).to_dict("records")}


_lock = threading.Lock()


def _refresh() -> None:
    """한 번에 하나만 계산한다. 이미 누가 계산 중이면 그냥 돌아간다."""
    if not _lock.acquire(blocking=False):
        return
    try:
        _cache["live"] = (time.time(), _compute())
    except Exception as e:   # 예보·계산 실패 → 이전 예측을 계속 쓰고 다음 요청 때 다시 시도
        print(f"실시간 예측 새로 계산 실패: {e}", flush=True)
    finally:
        _lock.release()


def live_forecast() -> dict:
    """오늘 이후 예보가 있는 날짜·시간대 전체 예측. 20분마다 새로 계산.

    계산은 메모리를 많이 써서(작은 서버에서 여러 개가 겹치면 멈춤) 한 번에 하나만 한다.
    20분이 지나면 지난 예측을 바로 돌려주고 뒤에서 새로 계산한다 → 사용자는 기다리지 않는다.
    처음 한 번(예측이 아직 없을 때)만 계산이 끝날 때까지 기다린다.
    """
    hit = _cache.get("live")
    if hit:
        if time.time() - hit[0] >= CACHE_SEC:
            threading.Thread(target=_refresh, daemon=True).start()
        return hit[1]
    with _lock:
        hit = _cache.get("live")
        if hit is None:
            _cache["live"] = (time.time(), _compute())
            hit = _cache["live"]
    return hit[1]


def now() -> datetime:
    """지금 한국 시간 (테스트에서 바꿔 끼울 수 있게 함수로)."""
    return datetime.now(kma.KST)


def open_slots() -> list[dict]:
    """고를 수 있는 시간대: 이미 끝난 시간대는 뺀다.
    (기상청 예보는 3시간마다 발표라 '14시 발표'에는 15시가 들어 있어, 17시에도 낮 10~16시가 남아 있을 수 있다)"""
    t = now()
    return [x for x in live_forecast()["slots"] if remaining_frac(t, pd.Timestamp(x["date"]), x["window"]) > 0]


PRED_COLS = ["pred_rentals", "pred_returns", "pred_net", "pred_net_q70"]


def slot(date: pd.Timestamp, window: str) -> pd.DataFrame | None:
    """그 시간대의 대여소별 예측. 이미 시작한 시간대는 남은 시간 비율만큼만 (끝났으면 None).
    sel.attrs['remaining'] = 남은 비율 (1이면 아직 시작 전)."""
    p = live_forecast()["pred"]
    sel = p[(p.date == date) & (p.window == window)]
    frac = remaining_frac(now(), date, window)
    if sel.empty or frac <= 0:
        return None
    sel = sel.set_index("st")
    if frac < 1:
        sel = sel.copy()
        cols = [c for c in PRED_COLS if c in sel.columns]
        sel[cols] = sel[cols] * frac
    sel.attrs["remaining"] = frac
    return sel