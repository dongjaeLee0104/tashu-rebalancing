"""타슈 실시간 재고를 10분마다 저장한다 (최근 흐름·빈 대여소 시간 측정용).

실행 (backend 폴더에서):  python collect_stock.py            # 10분 간격으로 계속
                          python collect_stock.py --once     # 한 번만
저장: data/stock/YYYY-MM-DD.csv  (ts, st, bikes) — 하루 한 파일, 한 줄씩 덧붙임 (중간에 꺼져도 안전)
      data/stock/stations.csv    (st, name, lat, lon, capacity) — 대여소 정보, 하루 한 번 갱신
컴퓨터가 켜져 있는 동안만 저장된다. 정각 기준 10분 간격(00, 10, 20 …분)에 맞춘다.
"""
import argparse
import csv
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from app.tashu import KST, TashuError, fetch

OUT = Path(__file__).resolve().parent / "data" / "stock"
INTERVAL_MIN = 10


def save(snap) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    day = OUT / f"{snap.ts:%Y-%m-%d}.csv"
    new = not day.exists()
    ts = snap.ts.strftime("%Y-%m-%d %H:%M:%S")
    with day.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts", "st", "bikes"])
        w.writerows((ts, st, int(b)) for st, b in snap.df.bikes.items())
    info = OUT / "stations.csv"
    if not info.exists() or datetime.fromtimestamp(info.stat().st_mtime).date() != datetime.now().date():
        snap.df[["name", "lat", "lon", "capacity"]].to_csv(info, encoding="utf-8")
    return len(snap.df)


def collect_once() -> None:
    try:
        snap = fetch()
        n = save(snap)
        print(f"{snap.ts:%m-%d %H:%M} 저장 {n}곳, 자전거 {int(snap.df.bikes.sum())}대, 빈 대여소 {int((snap.df.bikes == 0).sum())}곳", flush=True)
    except TashuError as e:
        print(f"{datetime.now(KST):%m-%d %H:%M} 실패: {e}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    if ap.parse_args().once:
        collect_once()
        return
    print(f"10분마다 저장 시작 → {OUT}", flush=True)
    while True:
        collect_once()
        now = datetime.now(KST)
        nxt = (now + timedelta(minutes=INTERVAL_MIN)).replace(second=0, microsecond=0)
        nxt = nxt.replace(minute=nxt.minute // INTERVAL_MIN * INTERVAL_MIN)
        time.sleep(max(5.0, (nxt - datetime.now(KST)).total_seconds()))


if __name__ == "__main__":
    sys.exit(main())
