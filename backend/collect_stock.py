"""타슈 실시간 재고를 10분마다 저장한다 (최근 흐름·빈 대여소 시간 측정용).

실행 (backend 폴더에서):  python collect_stock.py            # 10분 간격으로 계속
                          python collect_stock.py --once     # 한 번만
저장: data/stock/YYYY-MM-DD.csv  (ts, st, bikes) — 하루 한 파일, 한 줄씩 덧붙임 (중간에 꺼져도 안전)
      data/stock/stations.csv    (st, name, lat, lon, capacity) — 대여소 정보, 하루 한 번 갱신
정각 기준 10분 간격(00, 10, 20 …분)에 맞춘다.

서버(GitHub Actions)에서 쓸 때 (.github/workflows/collect-stock.yml):
  python collect_stock.py --out <비공개 저장소>/stock --minutes 350 --push --quiet
  --minutes N : N분 뒤 멈춤   --push : 1시간마다와 끝날 때 --out 이 속한 git 저장소에 커밋·푸시
  --quiet     : 재고 숫자를 출력하지 않음 (공개 저장소의 실행 기록에 데이터가 남지 않게, 타슈 약관 제14조)
"""
import argparse
import csv
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from app.tashu import KST, TashuError, fetch

OUT = Path(__file__).resolve().parent / "data" / "stock"
INTERVAL_MIN = 10


def save(snap, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    day = out / f"{snap.ts:%Y-%m-%d}.csv"
    new = not day.exists()
    ts = snap.ts.strftime("%Y-%m-%d %H:%M:%S")
    with day.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts", "st", "bikes"])
        w.writerows((ts, st, int(b)) for st, b in snap.df.bikes.items())
    info = out / "stations.csv"
    if not info.exists() or datetime.fromtimestamp(info.stat().st_mtime).date() != datetime.now().date():
        snap.df[["name", "lat", "lon", "capacity"]].to_csv(info, encoding="utf-8")
    return len(snap.df)


def collect_once(out: Path, quiet: bool) -> bool:
    try:
        snap = fetch()
        n = save(snap, out)
        if quiet:
            print(f"{snap.ts:%m-%d %H:%M} 저장 완료", flush=True)
        else:
            print(f"{snap.ts:%m-%d %H:%M} 저장 {n}곳, 자전거 {int(snap.df.bikes.sum())}대, 빈 대여소 {int((snap.df.bikes == 0).sum())}곳", flush=True)
        return True
    except TashuError as e:
        print(f"{datetime.now(KST):%m-%d %H:%M} 실패: {e}", flush=True)
        return False


def git_push(out: Path) -> None:
    """--out 이 속한 저장소에 커밋·푸시. 다른 실행과 겹쳐도 되도록 rebase 후 몇 번 다시 시도."""
    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(out), *args], capture_output=True, text=True)
    run("add", "-A", ".")
    if run("diff", "--cached", "--quiet").returncode == 0:
        return
    run("commit", "-q", "-m", f"재고 {datetime.now(KST):%m-%d %H:%M}")
    for _ in range(3):
        run("pull", "-q", "--rebase")
        if run("push", "-q").returncode == 0:
            print(f"{datetime.now(KST):%m-%d %H:%M} 비공개 저장소에 올림", flush=True)
            return
        time.sleep(10)
    print(f"{datetime.now(KST):%m-%d %H:%M} 올리기 실패 (다음에 다시 시도)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--minutes", type=float, default=0, help="이 시간(분)이 지나면 멈춤 (0 = 계속)")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.once:
        ok = collect_once(a.out, a.quiet)
        if a.push:
            git_push(a.out)
        return 0 if ok else 1
    print(f"10분마다 저장 시작{'' if a.quiet else f' → {a.out}'}", flush=True)
    end = time.time() + a.minutes * 60 if a.minutes else None
    last_push = time.time()
    saved = 0
    while True:
        saved += collect_once(a.out, a.quiet)
        if a.push and time.time() - last_push >= 3600:
            git_push(a.out)
            last_push = time.time()
        now = datetime.now(KST)
        nxt = (now + timedelta(minutes=INTERVAL_MIN)).replace(second=0, microsecond=0)
        nxt = nxt.replace(minute=nxt.minute // INTERVAL_MIN * INTERVAL_MIN)
        wait = max(5.0, (nxt - datetime.now(KST)).total_seconds())
        if end and time.time() + wait > end:
            break
        time.sleep(wait)
    if a.push:
        git_push(a.out)
    return 0 if saved else 1   # 한 번도 저장 못 하면 실패로 끝내 Actions 에 빨간색으로 보이게


if __name__ == "__main__":
    sys.exit(main())
