"""고른 시간대가 시작될 때의 재고 예상 = 지금 재고 + 그때까지의 예측 흐름.

타슈 API 재고는 '지금' 숫자다. 내일 출근 시간대를 계획하려면 그 사이에 빠져나가고 들어올 자전거를 반영해야 한다.
  예상 재고 = 지금 재고 − Σ(지금 ~ 시간대 시작 사이에 걸친 시간대의 예측 순유출 × 걸친 비율)
  - 시간대(출근 6~10, 낮 10~16, 퇴근 16~20) 중 일부만 걸치면 시간 비율만큼만 뺀다
  - 밤(20~6시)과 예보가 없는 시간대는 예측이 없어 흐름 0으로 둔다 (밤 이용은 적다)
  - 0대 아래로는 가지 않게 자른다. 거치대 크기로는 자르지 않는다: 실제로 거치대보다 많이 세워 둔 곳이 많다
    (12/4 95곳, 초과 541대. 거치대 5개에 47대인 곳도 있음) → 그런 곳이 가장 좋은 '가져올 곳'
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd

HOURS = {"am": (6, 10), "day": (10, 16), "pm": (16, 20)}


def window_start(date: pd.Timestamp, window: str) -> pd.Timestamp:
    return pd.Timestamp(date).normalize() + pd.Timedelta(hours=HOURS[window][0])


def project_stock(bikes: pd.Series, now: datetime | pd.Timestamp, date: pd.Timestamp, window: str,
                  pred: pd.DataFrame) -> tuple[pd.Series, float]:
    """(대여소별 예상 재고, 몇 시간 뒤인지). now 는 한국 시간(시간대 정보 있어도 됨).
    pred: st, date, window, pred_net (live.live_forecast()['pred'])."""
    now = pd.Timestamp(now)
    if now.tzinfo is not None:
        now = now.tz_convert("Asia/Seoul").tz_localize(None)
    start = window_start(date, window)
    ahead = (start - now).total_seconds() / 3600
    if ahead <= 0:                                  # 이미 시작한 시간대면 지금 재고 그대로
        return bikes.astype(int), 0.0
    flow = pd.Series(0.0, index=bikes.index)
    for (d, w), g in pred.groupby(["date", "window"]):
        s = window_start(d, w)
        e = s + pd.Timedelta(hours=HOURS[w][1] - HOURS[w][0])
        overlap = (min(e, start) - max(s, now)).total_seconds()
        if overlap <= 0:
            continue
        frac = overlap / (e - s).total_seconds()
        flow = flow.add(g.set_index("st").pred_net.reindex(bikes.index).fillna(0) * frac, fill_value=0)
    out = (bikes - flow).clip(lower=0)
    return out.round().astype(int), round(ahead, 1)


def remaining_frac(now: datetime | pd.Timestamp, date: pd.Timestamp, window: str) -> float:
    """시간대 중 아직 남은 비율: 시작 전 1, 진행 중이면 (끝 − 지금) / 길이, 끝났으면 0.
    이미 시작한 시간대는 지금 재고와 '남은 시간의' 예측만 비교해야 한다 (지난 시간의 대여는 이미 재고에 반영됨)."""
    now = pd.Timestamp(now)
    if now.tzinfo is not None:
        now = now.tz_convert("Asia/Seoul").tz_localize(None)
    s = window_start(date, window)
    e = s + pd.Timedelta(hours=HOURS[window][1] - HOURS[window][0])
    if now <= s:
        return 1.0
    if now >= e:
        return 0.0
    return (e - now) / (e - s)
