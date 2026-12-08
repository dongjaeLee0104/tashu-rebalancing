"""모은 실제 재고로 실시간 모드를 검증한다 (데이터가 쌓이면 다시 돌리면 된다).

실행 (backend 폴더에서):  python validate_stock.py
재고: data/stock/*.csv (내 컴퓨터) + data/stock_remote/stock/*.csv (비공개 저장소 clone). 둘 다 공개 금지.
출력: 집계 숫자만 (대여소별 원자료는 출력하지 않음)

1. 시작 때 예상 재고: 시간대 시작 N시간 전 재고 + 예측 흐름(app/projection.py) vs 실제 시작 때 재고
   비교 기준 = "지금 재고 그대로" (아무 예측 없이)
2. '모자랄 곳' 고르기: 시작 1시간 전에 고른 곳이 실제로 시간대 동안 비었나
   - 빈 시간 = 시간대 안 10분 기록 중 0대였던 횟수 × 10분
   - 놓친 대여(추정) = 예측 대여 속도 × 빈 시간 비율  (실제 대여 수요는 재고 기록으로 알 수 없어 예측으로 대신)
날씨: 지난 날짜는 기상청 예보를 다시 받을 수 없어 Open-Meteo(지난 이틀 + 예보)로 대신한다.
"""
from __future__ import annotations

import glob
import json
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

from app import kma, live
from app.projection import HOURS, project_stock, window_start

RETURN_IN_TIME, STOCK_THRESHOLD = 0.7, 1.0   # app/main.py 와 같은 값


def load_snapshots() -> pd.DataFrame:
    fs = glob.glob("data/stock/2026-*.csv") + glob.glob("data/stock_remote/stock/2026-*.csv")
    d = pd.concat([pd.read_csv(f, parse_dates=["ts"]) for f in fs], ignore_index=True)
    d["ts"] = d.ts.dt.floor("10min")
    d = d.drop_duplicates(["ts", "st"])
    return d.pivot(index="ts", columns="st", values="bikes").sort_index()


def weather(past_days: int) -> pd.DataFrame:
    q = urllib.parse.urlencode({
        "latitude": kma.LAT, "longitude": kma.LON, "timezone": "Asia/Seoul", "past_days": past_days, "forecast_days": 2,
        "hourly": "temperature_2m,apparent_temperature,precipitation,snowfall,relative_humidity_2m,wind_speed_10m,precipitation_probability",
    })
    with urllib.request.urlopen(f"https://api.open-meteo.com/v1/forecast?{q}", timeout=20) as r:
        h = pd.DataFrame(json.load(r)["hourly"])
    h = h.rename(columns={"time": "ts", "temperature_2m": "temp", "apparent_temperature": "feels_like", "precipitation": "precip",
                          "relative_humidity_2m": "humidity", "wind_speed_10m": "wind", "precipitation_probability": "pop"})
    h["ts"] = pd.to_datetime(h.ts)
    w = kma.to_windows(h)
    w["date"] = pd.to_datetime(w.date)
    return w


def at(snap: pd.DataFrame, t: pd.Timestamp) -> pd.Series | None:
    return snap.loc[t] if t in snap.index else None


def main() -> None:
    snap = load_snapshots()
    days = sorted({t.normalize() for t in snap.index})
    print(f"재고 기록 {len(snap)}개 ({snap.index[0]} ~ {snap.index[-1]}), 대여소 {snap.shape[1]}곳")
    w = weather(past_days=len(days) + 1)
    pred = live.predict(live.build_features(days, w))
    sts = snap.columns.intersection(pred.st.unique())
    snap = snap[sts]

    # ---- 1. 시작 때 예상 재고 ----
    print("\n[1] 시간대 시작 때 재고: 예상 vs 실제 (대여소 평균 오차, 대)")
    rows = []
    for d in days:
        for win in HOURS:
            s = window_start(d, win)
            actual = at(snap, s)
            if actual is None:
                continue
            for lead in (1, 2, 3, 4, 6, 8, 10, 12):
                b0 = at(snap, s - pd.Timedelta(hours=lead))
                if b0 is None:
                    continue
                proj, _ = project_stock(b0, s - pd.Timedelta(hours=lead), d, win, pred)
                ok = actual.notna() & b0.notna()
                err_p = (proj[ok] - actual[ok]).abs()
                err_n = (b0[ok] - actual[ok]).abs()
                busy = pred[(pred.date == d)].groupby("st").pred_rentals.sum().reindex(ok[ok].index).fillna(0)
                top = busy.sort_values(ascending=False).index[:100]   # 많이 쓰는 100곳
                rows.append({"slot": f"{d:%m/%d} {win}", "lead_h": lead,
                             "proj_mae": err_p.mean(), "naive_mae": err_n.mean(),
                             "proj_mae_top100": err_p[top].mean(), "naive_mae_top100": err_n[top].mean(),
                             "proj_empty_hit": ((proj[ok] == 0) == (actual[ok] == 0)).mean()})
    r = pd.DataFrame(rows)
    if len(r):
        print(r.round(3).to_string(index=False))
        g = r.groupby("lead_h")[["proj_mae", "naive_mae", "proj_mae_top100", "naive_mae_top100"]].mean().round(3)
        print("\n몇 시간 전에 예상했나별 평균:\n" + g.to_string())

    # ---- 2. '모자랄 곳' 고르기 ----
    print("\n[2] 시작 1시간 전에 고른 '모자랄 곳'이 실제로 비었나 (시간대 기록이 끝까지 있는 것만)")
    out = []
    for d in days:
        for win, (h0, h1) in HOURS.items():
            s, e = window_start(d, win), window_start(d, win) + pd.Timedelta(hours=h1 - h0)
            inside = snap[(snap.index >= s) & (snap.index < e)]
            b0 = at(snap, s - pd.Timedelta(hours=1))
            if b0 is None or len(inside) < (h1 - h0) * 6 - 1:
                continue
            p = pred[(pred.date == d) & (pred.window == win)].set_index("st").reindex(sts)
            proj, _ = project_stock(b0, s - pd.Timedelta(hours=1), d, win, pred)
            empty_frac = (inside == 0).mean()                 # 시간대 중 빈 시간 비율
            lost = p.pred_rentals * empty_frac                # 놓친 대여 추정
            empty30 = (inside == 0).sum() * 10 >= 30
            rules = {
                "재고 반영 (지금 앱: 대여−재고−0.7×반납 ≥ 1)": p.pred_rentals - proj - RETURN_IN_TIME * p.pred_returns >= STOCK_THRESHOLD,
                "  ├ 반납 비율 0.5": p.pred_rentals - proj - 0.5 * p.pred_returns >= STOCK_THRESHOLD,
                "  ├ 반납 비율 1.0": p.pred_rentals - proj - 1.0 * p.pred_returns >= STOCK_THRESHOLD,
                "  ├ 기준 2대 (12/8 전)": p.pred_rentals - proj - RETURN_IN_TIME * p.pred_returns >= 2,
                "  └ 기준 3대": p.pred_rentals - proj - RETURN_IN_TIME * p.pred_returns >= 3,
                "흐름만 (순유출 ≥ 4, 재고 모를 때)": p.pred_net >= 4,
                "단순: 예상 재고 ≤ 1 이고 예측 대여 ≥ 2": (proj <= 1) & (p.pred_rentals >= 2),
            }
            for name, m in rules.items():
                m = m.fillna(False)
                out.append({"slot": f"{d:%m/%d} {win}", "rule": name, "picked": int(m.sum()),
                            "hit": empty30[m].mean() if m.any() else np.nan,
                            "lost_cover": lost[m].sum() / lost.sum() if lost.sum() else np.nan,
                            "lost_total": lost.sum()})
    o = pd.DataFrame(out)
    if len(o):
        o["hit"] = (o.hit * 100).round(1)
        o["lost_cover"] = (o.lost_cover * 100).round(1)
        print("picked = 고른 곳 수, hit = 고른 곳 중 실제로 30분 이상 빈 비율(%), "
              "lost_cover = 놓친 대여(추정) 중 고른 곳에서 생긴 몫(%)")
        print(o.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
