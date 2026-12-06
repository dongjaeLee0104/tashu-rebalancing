"""재배치 추천 + 효과 시뮬레이션.

재배치 계획 (시간대 시작 전에 실행한다고 가정)
  1) 대여소별 '필요 대수'  = 시간대 예측 순유출 + 여유분 − 현재 재고   (> 0 이면 채워야 함)
     '보낼 수 있는 대수' = 현재 재고 − 시간대 동안 필요한 양 − 여유분 (자전거가 쌓일 곳만 후보)
  2) 짝짓기: 정해진 작업량(트럭 수 × 적재량 × 회차) 안에서 가장 많이 채우고, 같은 양이면 짧은 거리를 고르는
     정수 최적화 문제 (scipy milp)
  3) 트럭 경로: 각 트럭이 현재 위치에서 가장 가까운 '싣는 곳'부터 차례로 처리 (탐욕법)

현재 재고
  공개 데이터에 재고 이력이 없다. 두 가지 방식:
  - estimated(기본): 과거 기록으로 대여소별 '보통 시간대 시작 때 재고'를 추정해 전체 자전거를 나눠 준다
      (estimated_stock, 단서는 ml/src/stock_estimate.py). 실제 기록을 '모두 5대'보다 약 80% 더 잘 설명함
  - uniform: 모든 대여소 동일(base_stock)
  base_stock 은 '대여소당 평균 재고' (타슈 실시간 확인 ≈ 2대 → 기본 2대, BASE_STOCK).
  - live(실시간 모드): 타슈 Open API 의 현재 자전거 수 (app/tashu.py). 거치대 크기도 함께 받아
      '채울 수 있는 대수 ≤ 거치대 − 현재 재고' 로 제한한다 (make_plan 의 room).

효과 시뮬레이션 (재생 모드에서만 가능: 실제 대여·반납 기록이 있으므로)
  시간대 동안 1시간 단위로 재고를 굴려서 '자전거가 없어 못 빌린 건수(놓친 대여)'를 센다.
  재배치 없음 / 평균 방식 계획 / AI 계획 / 정답을 미리 안다고 가정한 계획(상한) 을 같은 조건으로 비교.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp

from .data import WINDOWS, get_store, window_rows

ROAD_FACTOR = 1.3  # 직선거리 → 도로거리 보정
K_NEAREST = 8      # 필요한 대여소마다 가까운 후보 몇 곳까지 고려할지


# 대여소당 평균 재고. 타슈 실시간 API로 확인한 값: 2026-12-04 자전거 약 2,700대 ÷ 대여소 1,376곳 ≈ 2대
# (빈 대여소 46%). 예전 가정 5대(전체 자전거 6,406대 기준)는 실제 거리에 나와 있는 수보다 훨씬 많았다.
BASE_STOCK = 2


@dataclass
class Params:
    base_stock: int = BASE_STOCK
    trucks: int = 2
    capacity: int = 20
    rounds: int = 2
    buffer: int = 0          # 예측보다 더 채울 여유분. 자전거가 적을 때(평균 2대) 1이면 보낼 곳이 거의 사라져 0으로 (docs/experiments.md)
    stock: str = "estimated"   # live(타슈 실시간 재고) / estimated(추정 분배) / uniform(모두 같게)

    @property
    def budget(self) -> int:
        return self.trucks * self.capacity * self.rounds


@dataclass
class Move:
    src: str
    dst: str
    bikes: int
    km: float


@dataclass
class Plan:
    moves: list[Move]
    total_need: int
    routes: list[list[Move]] = field(default_factory=list)
    route_km: list[float] = field(default_factory=list)
    # 트럭별 들르는 곳 순서와, 작업마다 (싣는 곳, 내리는 곳)이 그 순서의 몇 번째인지
    # 한 번에 싣고 가는 묶음(trip)은 여러 곳에서 싣고 한 곳에 내리거나, 한 곳에서 싣고 여러 곳에 내린다
    route_stops: list[list[str]] = field(default_factory=list)
    route_index: list[list[tuple[int, int]]] = field(default_factory=list)


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a)) * ROAD_FACTOR


SAFE_Q = 70  # '넉넉한' 계획에 쓸 분위수 (실험으로 정함)

# 재고 추정 규칙 (2026-07~09로 고르고 10월로 확인, docs/experiments.md)
#   대여소 몫 = max(최소로 있었어야 할 대수, 앞 시간에 쌓인 대수)의 최근 8주 90% 분위수 + 0.5
STOCK_Q, STOCK_PRIOR = 90, 0.5
# 보내는 대여소에 남겨 둘 대수의 분위수. 평균 5대 가정에선 90%가 좋았지만 실제 수준(2대)에선 보낼 곳이 사라져 70%로
RESERVE_Q = 70


def estimated_stock(date: pd.Timestamp, window: str, stations, avg: float) -> dict[str, int]:
    """전체 자전거(대여소당 평균 avg대 × 대여소 수)를 대여소별 추정 몫의 비율로 나눠 준다."""
    stations = pd.Index(stations)
    total = int(round(avg * len(stations)))
    prof = get_store().stock_profile
    if prof is None or len(stations) == 0:
        return {s: int(round(avg)) for s in stations}
    want = (date.to_period("M") - 1).start_time          # 그날 쓸 수 있는 기록의 끝 (전전달 말)
    cutoffs = prof.cutoff.unique()
    c = max([x for x in cutoffs if x <= want], default=min(cutoffs))
    g = prof[(prof.cutoff == c) & (prof.window == ("am" if window == "all" else window))].set_index("st").reindex(stations)
    need, carry = g[f"need_q{STOCK_Q}"].fillna(0).to_numpy(), g[f"carry_q{STOCK_Q}"].fillna(0).to_numpy()
    raw = np.maximum(need, carry) + STOCK_PRIOR
    share = raw / raw.sum() * total
    base = np.floor(share)
    left = total - int(base.sum())
    if left > 0:
        base[np.argsort(-(share - base))[:left]] += 1    # 반올림하면서 전체 수 유지
    return dict(zip(stations, base.astype(int)))


def stock_for(date: pd.Timestamp, window: str, params: "Params", stations) -> dict[str, int] | None:
    return estimated_stock(date, window, stations, params.base_stock) if params.stock == "estimated" else None


def reserve_for(date: pd.Timestamp, window: str, params: "Params") -> pd.Series | None:
    """보내는 대여소에 남겨 둘 대수 = 그 대여소가 시간대 중간에 보통 필요한 최대 대수(최근 8주 70%, RESERVE_Q).
    순유출 합계만 보면 '처음엔 빠져나가고 나중에 반납되는' 대여소에서 자전거를 가져가 손해가 났다 (docs/experiments.md)."""
    prof = get_store().stock_profile
    if params.stock not in ("estimated", "live") or prof is None:
        return None
    want = (date.to_period("M") - 1).start_time
    cutoffs = prof.cutoff.unique()
    c = max([x for x in cutoffs if x <= want], default=min(cutoffs))
    g = prof[(prof.cutoff == c) & (prof.window == ("am" if window == "all" else window))]
    return g.set_index("st")[f"need_q{RESERVE_Q}"]


def window_net(date: pd.Timestamp, window: str, source: str) -> tuple[pd.Series, pd.Series]:
    """대여소별 시간대 순유출 (필요 대수 계산용, 보낼 수 있는 대수 계산용).

    source
      ai_hourly : 1시간 모델 예측을 시간대로 합산 (첫 버전)
      ai        : 시간대 모델 예측 (없으면 ai_hourly)
      ai_safe   : 필요 대수는 시간대 모델의 높은 분위수(넉넉하게), 보낼 수 있는 대수는 평균 예측
      base      : 평균 방식
      actual    : 실제값 (정답을 미리 안다고 가정한 상한)
    """
    _, start, end = WINDOWS[window]
    fc = get_store().forecasts
    sel = fc[(fc.date == date) & (fc.hour >= start) & (fc.hour < end)]
    win = window_rows(date, window)

    def hourly(col_expr) -> pd.Series:
        return col_expr.groupby(sel.st).sum()

    if source == "actual":
        v = hourly(sel.rentals - sel.returns)
        return v, v
    if source == "base":
        v = hourly(sel.base_rentals - sel.base_returns)
        return v, v
    if source == "ai_hourly" or win is None:
        v = hourly(sel.pred_net)
        return v, v
    if source == "ai":
        return win.pred_net, win.pred_net
    if source == "ai_safe":
        return win[f"pred_net_q{SAFE_Q}"], win.pred_net
    raise ValueError(source)


def make_plan(net: pd.Series | tuple[pd.Series, pd.Series], params: Params, stock: dict[str, int] | None = None,
              reserve: pd.Series | None = None, room: pd.Series | None = None) -> Plan:
    """reserve: 대여소별로 시간대 중간에 필요할 수 있어 남겨 둘 대수 (보낼 수 있는 대수에서 뺀다).
    room: 대여소별 빈 거치대 수 (거치대 − 현재 재고). 주면 그보다 많이 채우지 않는다."""
    need_net, net = net if isinstance(net, tuple) else (net, net)
    st = get_store().stations.set_index("st")
    net = net[net.index.isin(st.index)]
    need_net = need_net.reindex(net.index).fillna(net)
    s0 = pd.Series({i: (stock or {}).get(i, params.base_stock) for i in net.index}, dtype=float)

    need = np.ceil(need_net + params.buffer - s0).clip(lower=0).astype(int)
    need[need_net < 1] = 0                     # 빠져나갈 예측이 없는 곳은 여유분 때문에 채우지 않는다 (먼 외곽에 1대씩 보내는 낭비 방지)
    if room is not None:
        need = np.minimum(need, room.reindex(need.index).fillna(np.inf)).astype(int)
    keep = reserve.reindex(net.index).fillna(0) if reserve is not None else 0
    give = np.floor(s0 - net.clip(lower=0) - params.buffer - keep).clip(lower=0).astype(int)
    give = give[(net <= -1) & (give > 0)]      # 자전거가 쌓일 곳에서만 가져온다
    need = need[need > 0]
    total_need = int(need.sum())
    if need.empty or give.empty:
        return Plan(moves=[], total_need=total_need)

    # 필요한 곳마다 가까운 후보 K곳만 변수로 만든다
    d_ids, s_ids = need.index.to_numpy(), give.index.to_numpy()
    dist = haversine_km(st.loc[d_ids, "lat"].to_numpy()[:, None], st.loc[d_ids, "lon"].to_numpy()[:, None],
                        st.loc[s_ids, "lat"].to_numpy()[None, :], st.loc[s_ids, "lon"].to_numpy()[None, :])
    k = min(K_NEAREST, len(s_ids))
    nearest = np.argsort(dist, axis=1)[:, :k]
    pairs = [(i, j) for i in range(len(d_ids)) for j in nearest[i]]
    n = len(pairs)
    cost = np.array([dist[i, j] for i, j in pairs])

    # 목적: 옮기는 대수 최대화(가중치 큼) + 같은 대수면 거리 최소화
    # 부족이 심한 곳을 먼저 채우도록 필요 대수가 클수록 가중치를 조금 더 준다
    sev = need.to_numpy()
    weight = 100 + 5 * np.log1p(np.array([sev[i] for i, _ in pairs]))
    c = cost - weight

    A_need = np.zeros((len(d_ids), n))
    A_give = np.zeros((len(s_ids), n))
    for v, (i, j) in enumerate(pairs):
        A_need[i, v] = 1
        A_give[j, v] = 1
    cons = [
        LinearConstraint(A_need, 0, need.to_numpy()),
        LinearConstraint(A_give, 0, give.to_numpy()),
        LinearConstraint(np.ones((1, n)), 0, params.budget),
    ]
    res = milp(c, constraints=cons, integrality=np.ones(n), bounds=Bounds(0, np.inf), options={"time_limit": 5})
    if res.x is None:
        return Plan(moves=[], total_need=total_need)
    x = np.round(res.x).astype(int)
    moves = [Move(src=s_ids[j], dst=d_ids[i], bikes=int(x[v]), km=float(dist[i, j]))
             for v, (i, j) in enumerate(pairs) if x[v] > 0]
    plan = Plan(moves=moves, total_need=total_need)
    _route(plan, params, st)
    return plan


def _trips(tasks: list[Move], capacity: int) -> list[list[Move]]:
    """같은 곳에 내리는 작업(여러 곳에서 싣고 한 번에 내리기)이나 같은 곳에서 싣는 작업(한 번 싣고 여러 곳에 내리기)을
    짐칸에 들어가는 만큼 한 묶음으로. 삼각형 부등식 때문에 묶어서 더 멀어지지 않는다 (A→C→B→C 대신 A→B→C)."""
    trips: list[dict] = []
    for t in sorted(tasks, key=lambda m: -m.bikes):
        for tr in trips:
            if tr["load"] + t.bikes > capacity:
                continue
            if tr["kind"] in (None, "drop") and tr["dst"] == t.dst:      # 여러 곳에서 싣고 한 곳에 내리기
                tr["kind"] = "drop"
            elif tr["kind"] in (None, "pick") and tr["src"] == t.src:    # 한 곳에서 싣고 여러 곳에 내리기
                tr["kind"] = "pick"
            else:
                continue
            tr["tasks"].append(t)
            tr["load"] += t.bikes
            break
        else:
            trips.append({"kind": None, "src": t.src, "dst": t.dst, "load": t.bikes, "tasks": [t]})
    return [tr["tasks"] for tr in trips]


def _trip_order(trip: list[Move], st: pd.DataFrame) -> tuple[list[Move], list[str]]:
    """묶음 안의 작업 순서와 들르는 곳 순서."""
    if len(trip) == 1:
        return trip, [trip[0].src, trip[0].dst]
    if trip[0].dst == trip[-1].dst and len({m.dst for m in trip}) == 1:
        # 여러 곳에서 싣기: 내리는 곳에서 먼 곳부터 싣고, 마지막에 내리는 곳과 가장 가까운 곳
        order = sorted(trip, key=lambda m: -_d(st, m.src, m.dst))
        return order, [m.src for m in order] + [order[0].dst]
    # 한 곳에서 싣고 여러 곳에 내리기: 가장 가까운 곳부터 차례로
    left, order, cur = list(trip), [], trip[0].src
    while left:
        i = int(np.argmin([_d(st, cur, m.dst) for m in left]))
        order.append(left.pop(i))
        cur = order[-1].dst
    return order, [order[0].src] + [m.dst for m in order]


def _route(plan: Plan, params: Params, st: pd.DataFrame) -> None:
    """트럭별 작업 순서. 적재량보다 큰 작업은 나누고, 묶을 수 있는 작업은 한 번에 싣고 가는 묶음으로 만든 뒤,
    가장 짧은 트럭이 가장 가까운 묶음을 가져간다 (같은 묶음은 반드시 같은 트럭)."""
    tasks: list[Move] = []
    for m in plan.moves:
        left = m.bikes
        while left > 0:
            b = min(left, params.capacity)
            tasks.append(Move(m.src, m.dst, b, m.km))
            left -= b
    if not tasks:
        return
    trips = [_trip_order(tr, st) for tr in _trips(tasks, params.capacity)]
    trip_km = [sum(_d(st, a, b) for a, b in zip(stops, stops[1:])) for _, stops in trips]

    pos: list[str | None] = [None] * params.trucks
    routes: list[list[Move]] = [[] for _ in range(params.trucks)]
    stops_of: list[list[str]] = [[] for _ in range(params.trucks)]
    index_of: list[list[tuple[int, int]]] = [[] for _ in range(params.trucks)]
    km = [0.0] * params.trucks
    left = list(range(len(trips)))
    while left:
        t = int(np.argmin(km))
        if pos[t] is None:
            # 첫 트럭은 첫 묶음, 다음 트럭들은 1호 출발점에서 가장 먼 묶음에서 시작 (서로 겹치지 않게)
            k = 0 if t == 0 else int(np.argmax([_d(st, stops_of[0][0], trips[i][1][0]) for i in left]))
            approach = 0.0
        else:
            ds = [_d(st, pos[t], trips[i][1][0]) for i in left]
            k = int(np.argmin(ds))
            approach = float(ds[k])
        i = left.pop(k)
        order, stops = trips[i]
        base = len(stops_of[t])
        stops_of[t].extend(stops)
        for m in order:
            # 이 작업의 싣는 곳·내리는 곳이 묶음 안 몇 번째 정류장인지
            si = stops.index(m.src) if stops.count(m.src) == 1 else 0
            di = len(stops) - 1 - stops[::-1].index(m.dst)
            routes[t].append(m)
            index_of[t].append((base + si, base + di))
        km[t] += approach + trip_km[i]
        pos[t] = stops[-1]
    plan.routes, plan.route_km = routes, km
    plan.route_stops, plan.route_index = stops_of, index_of


def _d(st: pd.DataFrame, a: str, b: str) -> float:
    return float(haversine_km(st.at[a, "lat"], st.at[a, "lon"], st.at[b, "lat"], st.at[b, "lon"]))


def simulate(date: pd.Timestamp, window: str, plan: Plan | None, params: Params,
             stock: dict[str, int] | None = None) -> dict:
    """실제 대여·반납 기록으로 시간대 동안 재고를 굴려 '놓친 대여'를 센다."""
    _, start, end = WINDOWS[window]
    fc = get_store().forecasts
    sel = fc[(fc.date == date) & (fc.hour >= start) & (fc.hour < end)]
    rent = sel.pivot_table(index="st", columns="hour", values="rentals", aggfunc="sum", fill_value=0)
    ret = sel.pivot_table(index="st", columns="hour", values="returns", aggfunc="sum", fill_value=0).reindex_like(rent).fillna(0)
    s = pd.Series({i: (stock or {}).get(i, params.base_stock) for i in rent.index}, dtype=float)

    moved = 0
    if plan:
        for m in plan.moves:
            if m.src in s.index and m.dst in s.index:
                b = min(m.bikes, s[m.src])   # 실제로 그만큼 있을 때만 옮긴다
                s[m.src] -= b
                s[m.dst] += b
                moved += b

    lost = 0.0
    empty = set()
    for h in rent.columns:
        avail = s + ret[h]
        served = np.minimum(rent[h], avail)
        miss = rent[h] - served
        lost += float(miss.sum())
        empty |= set(miss.index[miss > 0])
        s = avail - served
    return {"lost_rentals": int(round(lost)), "empty_stations": len(empty),
            "total_rentals": int(rent.to_numpy().sum()), "moved": int(moved)}
