"""한 번에 싣고 가는 묶음: 같은 곳에 내리는 작업 / 같은 곳에서 싣는 작업은 한 트럭이 한 번에."""
import pandas as pd

from app.rebalance import Move, Params, Plan, _route

# 가로로 늘어선 대여소 (경도만 다름, 0.01도 ≈ 0.9km)
ST = pd.DataFrame({"lat": [36.35] * 4, "lon": [127.30, 127.31, 127.32, 127.33]}, index=["A", "B", "C", "D"])


def route(moves, capacity=20, trucks=1):
    plan = Plan(moves=moves, total_need=sum(m.bikes for m in moves))
    _route(plan, Params(trucks=trucks, capacity=capacity, rounds=2), ST)
    return plan


def test_many_pickups_one_drop():
    p = route([Move("A", "C", 5, 0), Move("B", "C", 5, 0)])
    assert p.route_stops[0] == ["A", "B", "C"]                 # A에서 싣고 B에서 더 싣고 C에 한 번에
    assert sorted(p.route_index[0]) == [(0, 2), (1, 2)]


def test_one_pickup_many_drops():
    p = route([Move("A", "C", 5, 0), Move("A", "D", 5, 0)])
    assert p.route_stops[0] == ["A", "C", "D"]                 # A에서 한 번 싣고 C, D에 차례로
    assert sorted(p.route_index[0]) == [(0, 1), (0, 2)]


def test_capacity_limits_trip():
    p = route([Move("A", "C", 15, 0), Move("B", "C", 10, 0)])  # 합 25대 > 짐칸 20대 → 따로
    assert len(p.route_stops[0]) == 4


def test_trip_stays_on_one_truck_and_not_longer():
    moves = [Move("A", "C", 5, 0), Move("B", "C", 5, 0), Move("D", "B", 3, 0)]
    p = route(moves, trucks=2)
    owner = {(m.src, m.dst): t for t, r in enumerate(p.routes) for m in r}
    assert owner[("A", "C")] == owner[("B", "C")]
    assert sum(len(r) for r in p.routes) == 3 and sum(m.bikes for r in p.routes for m in r) == 13
