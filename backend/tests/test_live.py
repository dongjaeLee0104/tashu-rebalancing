"""실시간 모드 테스트. 날씨는 네트워크 대신 고정값으로 바꿔서 확인한다."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import live
from app.main import app

pytestmark = pytest.mark.skipif(not live.available(), reason="실시간 모델 파일 없음")

DATES = ["2026-12-04", "2026-12-05"]


@pytest.fixture(autouse=True)
def fake_weather(monkeypatch):
    rows = [{"date": d, "window": w, "temp": 5.0, "feels_like": 3.0, "precip": 10.0 if d == DATES[1] else 0.0,
             "precip_max": 3.0 if d == DATES[1] else 0.0, "snowfall": 0.0, "humidity": 60.0, "wind": 8.0, "pop_max": 30.0}
            for d in DATES for w in ("am", "day", "pm")]
    monkeypatch.setattr(live, "weather_forecast", lambda: {"source": "테스트", "base_time": "2026-12-03 23:00", "windows": rows})
    live._cache.clear()
    yield
    live._cache.clear()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_meta(client):
    m = client.get("/api/live/meta").json()
    assert m["weather_source"] == "테스트" and m["stock_mode"] == "estimated"
    assert {(s["date"], s["window"]) for s in m["slots"]} == {(d, w) for d in DATES for w in ("am", "day", "pm")}


def test_forecast_and_rain(client):
    sunny = client.get("/api/live/forecast", params={"date": DATES[0], "window": "am"}).json()
    rainy = client.get("/api/live/forecast", params={"date": DATES[1], "window": "am"}).json()
    assert len(sunny["items"]) > 1000 and sunny["items"][0]["actual_rentals"] is None
    assert rainy["summary"]["pred_total_rentals"] < sunny["summary"]["pred_total_rentals"]   # 비 오면 대여 감소


def test_station_and_rebalance(client):
    sid = client.get("/api/live/forecast", params={"date": DATES[0], "window": "am"}).json()["items"][0]["id"]
    st = client.get(f"/api/live/stations/{sid}").json()
    assert len(st["slots"]) == 6
    r = client.get("/api/live/rebalance", params={"date": DATES[0], "window": "am", "trucks": 2}).json()
    assert 0 < r["moved"] <= r["params"]["budget"] and r["effect"] == {}


def test_out_of_range(client):
    assert client.get("/api/live/forecast", params={"date": "2026-12-20", "window": "am"}).status_code == 404
    assert client.get("/api/live/forecast", params={"date": DATES[0], "window": "all"}).status_code == 422


def test_matches_training(monkeypatch):
    """백엔드 피처 계산이 학습 때(ml)와 같은지: 10월 예측을 다시 계산해 비교 (ml 결과 파일이 있을 때만)."""
    from pathlib import Path
    ref_path = Path(__file__).resolve().parents[2] / "ml" / "models" / "window_fc_live.parquet"
    w_path = Path(__file__).resolve().parents[2] / "ml" / "data" / "processed" / "weather_fc_d1.parquet"
    if not ref_path.exists() or not w_path.exists():
        pytest.skip("ml 결과 파일 없음")
    w = pd.read_parquet(w_path)
    w["date"], h = w.ts.dt.normalize(), w.ts.dt.hour
    rows = []
    for win, (s, e) in live.WINDOWS.items():
        x = w[(h >= s) & (h < e)].groupby("date").agg(temp=("temp", "mean"), feels_like=("feels_like", "mean"),
                                                      precip=("precip", "sum"), precip_max=("precip", "max"),
                                                      snowfall=("snowfall", "sum"), humidity=("humidity", "mean"),
                                                      wind=("wind", "mean")).reset_index()
        rows.append(x.assign(window=win))
    weather = pd.concat(rows)
    d = pd.Timestamp("2026-10-15")
    p = live.predict(live.build_features([d], weather[weather.date == d]))
    ref = pd.read_parquet(ref_path)
    m = p.merge(ref, on=["st", "date", "window"], suffixes=("", "_ml"))
    assert len(m) > 3000
    assert (m.pred_net - m.pred_net_ml).abs().max() < 1e-3
