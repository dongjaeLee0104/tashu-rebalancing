"""필요한 트럭 수 추천.

트럭을 1대씩 늘려 가며 같은 조건으로 계획을 만들고, '1대 더 보냈을 때 더 옮기게 되는 대수'가
트럭 1대 작업량(적재량 × 왕복)의 MIN_GAIN 비율보다 작아지면 거기서 멈춘다.
  - 예측만으로 정하므로 실시간에서도 쓸 수 있다
  - 성과 검증(10월)에서는 트럭 수별 실제 살린 대여도 함께 계산해 추천이 맞았는지 확인한다
"""
from __future__ import annotations

from dataclasses import replace

import pandas as pd

from .rebalance import Params, make_plan, simulate

MAX_TRUCKS = 6
MIN_GAIN = 0.5   # 1대 더 보내서 그 트럭 작업량의 절반도 못 채우면 그만 (docs/experiments.md)


def truck_options(net, p: Params, stock, reserve, room=None, max_trucks: int = MAX_TRUCKS,
                  sim: tuple[pd.Timestamp, str] | None = None) -> dict:
    """트럭 1~max_trucks 대별 계획 요약 + 추천. sim=(날짜, 시간대)이면 실제 기록으로 살린 대여도 계산."""
    none = simulate(sim[0], sim[1], None, p, stock)["lost_rentals"] if sim else None
    rows, prev = [], 0
    for t in range(1, max_trucks + 1):
        q = replace(p, trucks=t)
        plan = make_plan(net, q, stock, reserve, room)
        moved = sum(m.bikes for m in plan.moves)
        row = {"trucks": t, "moved": moved, "gain": moved - prev, "total_need": plan.total_need,
               "route_km": round(sum(plan.route_km), 1)}
        if sim:
            row["saved_rentals"] = none - simulate(sim[0], sim[1], plan, q, stock)["lost_rentals"]
        rows.append(row)
        prev = moved
    return {"options": rows, "recommended": recommend(rows, p.capacity * p.rounds), "lost_without": none}


def recommend(rows: list[dict], per_truck: int) -> int:
    """1대 더 늘렸을 때 늘어나는 옮긴 대수가 트럭 1대 작업량의 MIN_GAIN 미만이 되기 직전의 트럭 수 (최소 1대)."""
    best = 1
    for r in rows[1:]:
        if r["gain"] < MIN_GAIN * per_truck:
            break
        best = r["trucks"]
    return best
