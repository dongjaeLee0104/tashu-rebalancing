"""기상청 단기예보 변환 테스트 (네트워크 없이)."""
from datetime import datetime

import pandas as pd

from fastapi.testclient import TestClient

from app import kma
from app.main import app


def test_grid_daejeon():
    assert kma.latlon_to_grid(36.35, 127.38) == (67, 100)
    assert kma.latlon_to_grid(37.5665, 126.9780) == (60, 127)   # 서울시청 (기상청 표 기준)


def test_parse_amount():
    rain = ("강수없음",)
    assert kma.parse_amount("강수없음", rain) == 0
    assert kma.parse_amount("1mm 미만", rain) == 0.5
    assert kma.parse_amount("1.0mm 미만", rain) == 0.5
    assert kma.parse_amount("30.0~50.0mm", rain) == 40
    assert kma.parse_amount("50.0mm 이상", rain) == 50
    assert kma.parse_amount("2.5mm", rain) == 2.5
    assert kma.parse_amount("적설없음", ("적설없음",)) == 0


def test_latest_base():
    assert kma.latest_base(datetime(2026, 12, 3, 5, 20, tzinfo=kma.KST)).hour == 5
    assert kma.latest_base(datetime(2026, 12, 3, 5, 10, tzinfo=kma.KST)).hour == 2     # 발표 직후는 이전 발표
    b = kma.latest_base(datetime(2026, 12, 3, 1, 0, tzinfo=kma.KST))
    assert (b.day, b.hour) == (2, 23)


def _items():
    items = []
    for h in range(6, 10):
        t = f"{h:02d}00"
        for cat, v in (("TMP", "10"), ("REH", "50"), ("WSD", "2"), ("PCP", "1mm 미만" if h == 7 else "강수없음"),
                       ("SNO", "적설없음"), ("POP", "30")):
            items.append({"fcstDate": "20261204", "fcstTime": t, "category": cat, "fcstValue": v})
    return items


def test_to_windows_units():
    h = kma.to_hourly(_items())
    assert len(h) == 4 and h.wind.iloc[0] == 7.2          # 2 m/s → 7.2 km/h
    w = kma.to_windows(h)
    assert list(w.window) == ["am"]                         # 낮·퇴근은 예보 시간이 모자라 제외
    assert w.precip.iloc[0] == 0.5 and w.pop_max.iloc[0] == 30


def test_today_partial_window():
    """오늘 진행 중인 시간대(낮 13~15시만 남음)는 남은 시간으로 쓰고, 내일 일부만 있는 시간대는 뺀다."""
    ts = pd.date_range("2026-12-04 13:00", periods=4, freq="h").append(pd.date_range("2026-12-05 06:00", periods=2, freq="h"))
    h = pd.DataFrame({"ts": ts, "temp": 5.0, "feels_like": 3.0, "precip": 1.0, "snowfall": 0.0, "humidity": 50.0,
                      "wind": 5.0, "pop": 40})
    w = kma.to_windows(h)
    assert list(zip(w.date, w.window)) == [("2026-12-04", "day")]   # 퇴근은 16시 1시간뿐이라 제외
    day = w[w.window == "day"].iloc[0]
    assert day.precip == 6.0                                      # 3시간 3mm → 6시간 기준 6mm


def test_endpoint_without_key(monkeypatch):
    monkeypatch.setattr(kma, "KMA_API_KEY", "")
    with TestClient(app) as c:
        assert c.get("/api/weather/forecast").status_code == 503
