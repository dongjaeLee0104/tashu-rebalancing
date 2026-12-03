"""테스트 기간(10월) 전체 재배치 효과 리포트.

같은 조건(초기 재고, 트럭 작업량)에서 계획 방식만 바꿔 '놓친 대여'를 비교한다.
  none   : 재배치 안 함
  base   : 평균 방식 예측으로 계획
  ai_hourly : 1시간 모델 합산으로 계획 (첫 버전)
  ai     : 시간대 모델로 계획
  ai_safe: 시간대 모델 + 넉넉한 예측(분위수)으로 계획
  actual : 실제 결과를 미리 안다고 가정한 계획 (도달 가능한 상한)
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

from .data import get_store
from .rebalance import Params, make_plan, reserve_for, simulate, stock_for, window_net

SOURCES = ["none", "base", "ai_hourly", "ai", "ai_safe", "actual"]


@lru_cache(maxsize=16)
def monthly_report(window: str, base_stock: int, trucks: int, capacity: int, rounds: int, stock: str = "estimated") -> dict:
    p = Params(base_stock=base_stock, trucks=trucks, capacity=capacity, rounds=rounds, stock=stock)
    fc = get_store().forecasts
    dates = sorted(get_store().forecasts.date.unique())
    rows = []
    for d in dates:
        d = pd.Timestamp(d)
        stock = stock_for(d, window, p, fc[fc.date == d].st.unique())
        keep = reserve_for(d, window, p)
        for src in SOURCES:
            plan = None if src == "none" else make_plan(window_net(d, window, src), p, stock, keep)
            r = simulate(d, window, plan, p, stock)
            rows.append({"date": d.date().isoformat(), "source": src, **r,
                         "route_km": round(sum(plan.route_km), 1) if plan else 0.0})
    df = pd.DataFrame(rows)
    tot = df.groupby("source")[["lost_rentals", "moved", "route_km", "total_rentals"]].sum()
    none_lost = tot.at["none", "lost_rentals"]
    summary = {
        s: {
            "lost_rentals": int(tot.at[s, "lost_rentals"]),
            "saved_rentals": int(none_lost - tot.at[s, "lost_rentals"]),
            "saved_pct": round(float((none_lost - tot.at[s, "lost_rentals"]) / none_lost * 100), 1) if none_lost else 0.0,
            "moved": int(tot.at[s, "moved"]),
            "saved_per_bike": round(float((none_lost - tot.at[s, "lost_rentals"]) / tot.at[s, "moved"]), 2)
            if tot.at[s, "moved"] else 0.0,
            "route_km": round(float(tot.at[s, "route_km"]), 1),
        }
        for s in SOURCES
    }
    daily = df.pivot(index="date", columns="source", values="lost_rentals").reset_index().to_dict("records")
    return {"window": window, "params": p.__dict__ | {"budget": p.budget}, "days": len(dates),
            "total_rentals": int(tot.at["none", "total_rentals"]), "summary": summary, "daily": daily}
