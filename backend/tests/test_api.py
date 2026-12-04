from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_meta_and_stations():
    m = client.get("/api/meta").json()
    assert m["dates"]["min"] <= m["dates"]["default"] <= m["dates"]["max"]
    st = client.get("/api/stations").json()
    assert len(st) > 1000 and {"id", "name", "lat", "lon"} <= st[0].keys()


def test_forecast_shape_and_risk():
    r = client.get("/api/forecast", params={"date": "2026-10-15", "window": "am"}).json()
    assert r["summary"]["shortage"] == sum(i["risk"] == "shortage" for i in r["items"])
    for i in r["items"]:
        if i["risk"] == "shortage":
            assert i["pred_net"] >= r["threshold"]


def test_station_hourly_has_24_hours():
    st = client.get("/api/stations").json()[1]["id"]
    r = client.get(f"/api/stations/{st}/hourly", params={"date": "2026-10-15"}).json()
    assert len(r["hours"]) == 24


def test_errors():
    assert client.get("/api/forecast", params={"date": "2025-01-01"}).status_code == 404
    assert client.get("/api/forecast", params={"window": "xx"}).status_code == 422
    assert client.get("/api/stations/NOPE/hourly").status_code == 404


def test_rebalance_plan_respects_budget_and_saves():
    r = client.get("/api/rebalance", params={"date": "2026-10-15", "window": "am", "trucks": 2, "capacity": 20, "rounds": 2}).json()
    assert r["moved"] <= r["params"]["budget"]
    assert sum(t["bikes"] for t in r["tasks"]) == r["moved"]
    assert all(t["bikes"] <= r["params"]["capacity"] for t in r["tasks"])
    assert r["effect"]["plan"]["lost_rentals"] <= r["effect"]["none"]["lost_rentals"]


def test_report_ordering():
    r = client.get("/api/report", params={"window": "am"}).json()
    s = r["summary"]
    assert s["none"]["saved_rentals"] == 0
    assert s["actual"]["lost_rentals"] <= s["ai"]["lost_rentals"]


def test_estimated_stock_keeps_total():
    """추정 재고: 전체 자전거 수(평균 × 대여소 수)는 그대로, 대여소마다 다르게 나눠진다."""
    import pandas as pd
    from app.rebalance import estimated_stock
    from app.data import get_store
    fc = get_store().forecasts
    d = pd.Timestamp("2026-10-15")
    sts = fc[fc.date == d].st.unique()
    s = estimated_stock(d, "am", sts, 5)
    assert sum(s.values()) == 5 * len(sts)
    assert len(set(s.values())) > 3 and min(s.values()) >= 0


def test_rebalance_stock_modes():
    with TestClient(app) as c:
        for stock in ("estimated", "uniform"):
            r = c.get("/api/rebalance", params={"date": "2026-10-15", "window": "am", "stock": stock}).json()
            assert r["params"]["stock"] == stock and r["moved"] <= r["params"]["budget"]
        f = c.get("/api/forecast", params={"date": "2026-10-15", "window": "am"}).json()
        assert f["items"][0]["stock"] is not None


def test_trucks_replay():
    r = client.get("/api/trucks", params={"date": "2026-10-15", "window": "am"}).json()
    assert r["per_truck"] == 40 and 1 <= r["recommended"] <= 6
    opts = r["options"]
    assert all(o["saved_rentals"] is not None for o in opts) and r["lost_without"] > 0
    assert opts[-1]["saved_rentals"] >= opts[0]["saved_rentals"]
