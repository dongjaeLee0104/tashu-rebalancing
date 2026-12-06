"""실제 도로 경로 (OSRM 길찾기 엔진).

트럭 한 대의 정류장(싣는 곳 → 내리는 곳 → 다음 싣는 곳 → …)을 한 번에 물어보고,
구간(leg)마다 도로를 따라가는 좌표 · 거리 · 예상 시간을 받는다.
- 배포 서버: 같은 docker compose 안의 OSRM (대전 주변 OpenStreetMap 도로, deploy/osrm)
- 내 컴퓨터: OSRM 공개 시험 서버 (개발용, 느리고 가끔 멈춤)
- 실패하면 None → 화면은 직선으로 그린다
한계: OpenStreetMap 도로 기준 승용차 최단 경로. 실시간 교통·트럭 통행 제한은 모른다.
"""
from __future__ import annotations

import json
import urllib.request
from functools import lru_cache

from .config import OSRM_URL

TIMEOUT = 8


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
        return json.load(r)


@lru_cache(maxsize=512)
def _route(stops: tuple[tuple[float, float], ...]) -> tuple | None:
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in stops)
    url = f"{OSRM_URL}/route/v1/driving/{coords}?overview=false&steps=true&geometries=geojson"
    try:
        res = _get(url)
    except Exception:
        return None
    if res.get("code") != "Ok" or not res.get("routes"):
        return None
    legs = []
    for leg in res["routes"][0]["legs"]:
        path: list[tuple[float, float]] = []
        for step in leg["steps"]:
            for lon, lat in step["geometry"]["coordinates"]:
                p = (round(lat, 5), round(lon, 5))
                if not path or path[-1] != p:
                    path.append(p)
        legs.append((tuple(path), leg["distance"] / 1000, leg["duration"] / 60))
    return tuple(legs)


def truck_legs(stops: list[tuple[float, float]]) -> list[dict] | None:
    """정류장 n곳 → 구간 n−1개 [{path: [[lat, lon], …], km, min}]. 길찾기 엔진을 못 쓰면 None."""
    if not OSRM_URL or len(stops) < 2:
        return None
    legs = _route(tuple((round(a, 6), round(b, 6)) for a, b in stops))
    if legs is None:
        return None
    return [{"path": [list(p) for p in path], "km": km, "min": mins} for path, km, mins in legs]
