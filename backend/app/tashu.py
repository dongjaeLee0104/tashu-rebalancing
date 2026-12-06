"""타슈 Open API: 대여소별 현재 자전거 수 (실시간 재고).

  주소: https://bikeapp.tashu.or.kr:50041/v1/openapi/station   (GET, 헤더 api-token, JSON)
  키: backend/.env 의 TASHU_API_KEY (타슈 앱 > 자전거정보 > OpenAPI 에서 신청)
  응답: results[] = id, name, x_pos(위도), y_pos(경도), address, parking_count(현재 자전거 수),
        name_cn 끝에 '/ 10' 처럼 거치대 크기가 적혀 있다.
  하루 호출 한도가 있으므로 2분 캐시. 10분 저장은 collect_stock.py.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd

from .config import TASHU_API_KEY

URL = "https://bikeapp.tashu.or.kr:50041/v1/openapi/station"
KST = timezone(timedelta(hours=9))
CACHE_SEC = 120
STALE_OK_SEC = 10 * 60   # 이보다 덜 오래된 재고는 일단 보여주고 뒤에서 새로 받는다

_cache: tuple[float, "Snapshot"] | None = None


class TashuError(RuntimeError):
    pass


class Snapshot:
    def __init__(self, ts: datetime, df: pd.DataFrame):
        self.ts = ts          # 받은 시각 (한국 시간)
        self.df = df          # index st: bikes, capacity, name, lat, lon

    @property
    def stock(self) -> dict[str, int]:
        return self.df.bikes.to_dict()

    @property
    def capacity(self) -> pd.Series:
        return self.df.capacity


def available() -> bool:
    return bool(TASHU_API_KEY)


def fetch() -> Snapshot:
    if not TASHU_API_KEY:
        raise TashuError("TASHU_API_KEY 가 설정되지 않았습니다 (backend/.env)")
    req = urllib.request.Request(URL, headers={"api-token": TASHU_API_KEY})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # 키가 남지 않도록 자세한 요청 정보는 쓰지 않는다
        raise TashuError(f"타슈 API 호출 실패: {type(e).__name__}") from None
    rows = body.get("results") if isinstance(body, dict) else None
    if not rows:
        raise TashuError("타슈 API 응답에 대여소 목록이 없습니다")
    df = pd.DataFrame(rows)
    cap = df.name_cn.astype(str).map(lambda s: re.search(r"/\s*(\d+)\s*$", s))
    out = pd.DataFrame({
        "st": df.id.astype(str),
        "bikes": pd.to_numeric(df.parking_count, errors="coerce").fillna(0).astype(int),
        "capacity": [float(m.group(1)) if m else float("nan") for m in cap],
        "name": df.name, "lat": pd.to_numeric(df.x_pos, errors="coerce"), "lon": pd.to_numeric(df.y_pos, errors="coerce"),
    }).drop_duplicates("st").set_index("st")
    return Snapshot(datetime.now(KST), out)


_lock = threading.Lock()


def refresh() -> None:
    """새 재고 받기 (한 번에 하나만). 실패하면 이전 재고를 그대로 둔다."""
    global _cache
    if not _lock.acquire(blocking=False):
        return
    try:
        _cache = (time.time(), fetch())
    except Exception as e:
        print(f"타슈 재고 새로 받기 실패: {e}", flush=True)
    finally:
        _lock.release()


def current() -> Snapshot:
    """2분마다 새로 받는 현재 재고.

    2분이 지났어도 10분 안이면 이전 재고를 바로 돌려주고 뒤에서 새로 받는다 (받는 데 3~4초 걸려서).
    처음이거나 10분보다 오래됐으면 받을 때까지 기다린다.
    """
    global _cache
    hit = _cache
    if hit:
        age = time.time() - hit[0]
        if age < CACHE_SEC:
            return hit[1]
        if age < STALE_OK_SEC:
            threading.Thread(target=refresh, daemon=True).start()
            return hit[1]
    snap = fetch()
    _cache = (time.time(), snap)
    return snap
