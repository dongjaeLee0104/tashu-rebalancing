"""ml/ 에서 내보낸 artifacts 를 서버 시작 시 한 번 읽어 메모리에 둔다."""
import json
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

from .config import ARTIFACTS_DIR

WINDOWS = {
    "am": ("출근", 6, 10),
    "day": ("낮", 10, 16),
    "pm": ("퇴근", 16, 20),
    "all": ("하루", 0, 24),
}


@dataclass
class Store:
    stations: pd.DataFrame
    forecasts: pd.DataFrame
    weather: pd.DataFrame
    meta: dict
    window_fc: pd.DataFrame | None = None   # 시간대 단위 모델 예측 (있으면 우선 사용). 실시간용 모델이 있으면 그것
    window_model: str = ""                  # live: 실시간용 모델(전전달 기록 + 전날 예보) / recent: 기존 모델(어제 기록 + 관측 날씨)
    stock_profile: pd.DataFrame | None = None   # 대여소별 재고 추정 단서 (ml/src/stock_estimate.py)


@lru_cache(maxsize=1)
def get_store() -> Store:
    st = pd.read_parquet(ARTIFACTS_DIR / "stations.parquet")
    fc = pd.read_parquet(ARTIFACTS_DIR / "forecasts.parquet")
    fc["date"] = fc.ts.dt.normalize()
    fc["hour"] = fc.ts.dt.hour
    w = pd.read_parquet(ARTIFACTS_DIR / "weather.parquet")
    meta = json.loads((ARTIFACTS_DIR / "meta.json").read_text(encoding="utf-8"))
    # 성과 검증은 실제 시연과 같은 조건(실시간용 모델)으로. 없으면 기존 시간대 모델
    live_path, recent_path = ARTIFACTS_DIR / "window_forecasts_live.parquet", ARTIFACTS_DIR / "window_forecasts.parquet"
    wpath, model = (live_path, "live") if live_path.exists() else (recent_path, "recent")
    wfc = pd.read_parquet(wpath) if wpath.exists() else None
    spath = ARTIFACTS_DIR / "stock_profile.parquet"
    sp = pd.read_parquet(spath) if spath.exists() else None
    return Store(stations=st, forecasts=fc, weather=w, meta=meta, window_fc=wfc, window_model=model if wfc is not None else "", stock_profile=sp)


def window_rows(date: pd.Timestamp, window: str) -> pd.DataFrame | None:
    """시간대 모델 예측 (출근/낮/퇴근만). 없으면 None → 1시간 모델 합산을 쓴다."""
    wfc = get_store().window_fc
    if wfc is None or window not in ("am", "day", "pm"):
        return None
    return wfc[(wfc.date == date) & (wfc.window == window)].set_index("st")


def window_forecast(date: pd.Timestamp, window: str) -> pd.DataFrame:
    """대여소별로 선택 시간대의 예측·실제 합계."""
    _, start, end = WINDOWS[window]
    fc = get_store().forecasts
    sel = fc[(fc.date == date) & (fc.hour >= start) & (fc.hour < end)]
    agg = sel.groupby("st").agg(
        pred_rentals=("pred_rentals", "sum"),
        pred_returns=("pred_returns", "sum"),
        pred_net=("pred_net", "sum"),
        actual_rentals=("rentals", "sum"),
        actual_returns=("returns", "sum"),
    )
    agg["actual_net"] = agg.actual_rentals - agg.actual_returns
    win = window_rows(date, window)
    if win is not None:  # 시간대 모델이 있으면 예측값을 교체 (실제값은 그대로)
        for c in ("pred_rentals", "pred_returns", "pred_net"):
            agg[c] = win[c].reindex(agg.index).fillna(agg[c])
    return agg.reset_index()
