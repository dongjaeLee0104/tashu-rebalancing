"""대여소별 '보통 시간대 시작 때 재고' 추정 (타슈 실시간 재고 API 연결 전까지 사용).

공개 데이터에는 재고 기록이 없다. 대신 두 가지 단서를 쓴다.

1) 최소로 있었어야 할 대수 (need)
   기록된 대여는 실제로 일어난 일이다. 시간대 동안 '대여 − 반납'을 1시간씩 누적했을 때 가장 컸던 값만큼은
   시간대 시작 때 자전거가 있었어야 한다. (예: 출근 시간에 연달아 8대가 빠져나갔다면 6시에 최소 8대)
2) 앞 시간에 쌓인 대수 (carry)
   시간대 직전 기간에 반납이 대여보다 많았다면 그만큼 자전거가 쌓여 있다.
   출근(6시) ← 전날 16시~새벽 6시, 낮(10시) ← 6~10시, 퇴근(16시) ← 10~16시

대여소별로 최근 8주(실시간에서 구할 수 있는 기록: 전전달 말까지) 값의 분위수를 구해 저장한다.
실제 재고 = 전체 자전거 수를 이 값의 비율로 나눠 준 것 (백엔드 rebalance.estimated_stock).

사용법: python src/stock_estimate.py
출력: ../backend/artifacts/stock_profile.parquet  (cutoff, st, window, need_q50/70/90/100, carry_q50/70/90/100)
"""
import time

import numpy as np
import pandas as pd

from features import P

OUT = "../backend/artifacts/stock_profile.parquet"
WINDOWS = {"am": (6, 10), "day": (10, 16), "pm": (16, 20)}
QS = (0.5, 0.7, 0.9, 1.0)
DAYS = 56


def daily_clues() -> pd.DataFrame:
    h = pd.read_parquet(P / "hourly.parquet", columns=["st", "ts", "rentals", "returns", "is_outage"])
    h["st"] = h.st.astype(str)
    h["date"] = h.ts.dt.normalize()
    h["hour"] = h.ts.dt.hour
    h["net"] = (h.rentals - h.returns).astype("int32")
    out = []
    for w, (s, e) in WINDOWS.items():
        x = h[(h.hour >= s) & (h.hour < e)].sort_values(["st", "date", "hour"])
        x = x.assign(cum=x.groupby(["st", "date"]).net.cumsum())
        need = x.groupby(["st", "date"]).agg(need=("cum", "max"), outage=("is_outage", "max")).reset_index()
        need["need"] = need.need.clip(lower=0)
        # 직전 기간 (출근은 전날 16시 ~ 당일 6시)
        if w == "am":
            y = h[(h.hour >= 16) | (h.hour < 6)]
            key = y.date + pd.to_timedelta((y.hour >= 16).astype(int), unit="D")
        else:
            ps, pe = {"day": (6, 10), "pm": (10, 16)}[w]
            y = h[(h.hour >= ps) & (h.hour < pe)]
            key = y.date
        carry = (-y.net).groupby([y.st, key.rename("date")]).sum().clip(lower=0).rename("carry").reset_index()
        d = need.merge(carry, on=["st", "date"], how="left")
        d["window"] = w
        out.append(d)
    d = pd.concat(out, ignore_index=True)
    d.loc[d.outage == 1, ["need", "carry"]] = np.nan          # 장애일은 기록 없음
    return d.drop(columns="outage")


def profile(d: pd.DataFrame) -> pd.DataFrame:
    months = pd.period_range(d.date.min(), d.date.max() + pd.offsets.MonthBegin(2), freq="M")
    rows = []
    for m in months:
        c = (m - 1).start_time                              # 이 달 예측에 쓸 수 있는 기록의 끝 (전전달 말)
        x = d[(d.date >= c - pd.Timedelta(days=DAYS)) & (d.date < c)]
        if x.empty:
            continue
        g = x.groupby(["st", "window"])
        q = pd.concat({f"{v}_q{int(qq * 100)}": g[v].quantile(qq) for v in ("need", "carry") for qq in QS}, axis=1)
        q["days"] = g.need.count()
        q = q.reset_index()
        q["cutoff"] = c
        rows.append(q)
    return pd.concat(rows, ignore_index=True)


def main() -> None:
    t0 = time.time()
    d = daily_clues()
    print(f"일별 단서 {len(d):,}행, {time.time() - t0:.0f}s", flush=True)
    p = profile(d)
    num = [c for c in p.columns if c.startswith(("need_", "carry_"))]
    p[num] = p[num].astype("float32")
    p.to_parquet(OUT, index=False)
    print(f"재고 프로필 {len(p):,}행 (cutoff {p.cutoff.nunique()}개) → {OUT}, {time.time() - t0:.0f}s")
    last = p[p.cutoff == p.cutoff.max()]
    print(last.groupby("window")[["need_q70", "carry_q70"]].describe().round(1).T.to_string())


if __name__ == "__main__":
    main()
