"""실제 도로 경로: 트럭 정류장마다 구간이 붙고, 길찾기에 실패하면 직선으로 돌아간다."""
from fastapi.testclient import TestClient

from app import routing
from app.main import app

Q = dict(date="2026-10-15", window="am", source="ai_safe", base_stock=2, trucks=2, capacity=20, rounds=2, stock="estimated")


def fake_legs(stops):
    return [{"path": [list(a), [(a[0] + b[0]) / 2, a[1]], list(b)], "km": 2.0, "min": 5.0} for a, b in zip(stops, stops[1:])]


def test_road_paths(monkeypatch):
    monkeypatch.setattr(routing, "truck_legs", fake_legs)
    r = TestClient(app).get("/api/rebalance", params=Q).json()
    assert r["routing"] == "road" and r["tasks"]
    for t in r["tasks"]:
        assert t["path"][0] == [t["src"]["lat"], t["src"]["lon"]] and t["path"][-1] == [t["dst"]["lat"], t["dst"]["lon"]]
        assert t["road_km"] == 2.0 and t["road_min"] == 5.0
        assert (t["approach"] is None) == (t["seq"] == 1)          # 첫 작업만 빈 차 이동이 없다
    n = {k: sum(t["truck"] == k for t in r["tasks"]) for k in (1, 2)}
    assert r["route_km"] == [round(2.0 * (2 * n[k] - 1), 1) for k in (1, 2) if n[k]]   # 구간 수 = 정류장 − 1


def test_straight_fallback(monkeypatch):
    monkeypatch.setattr(routing, "truck_legs", lambda stops: None)
    r = TestClient(app).get("/api/rebalance", params=Q).json()
    assert r["routing"] == "straight" and r["route_min"] is None
    assert all(t["path"] is None for t in r["tasks"])
