"""'한 달 효과' 기본 조건 리포트를 미리 계산해 artifacts/report_cache.json 에 저장 (작은 서버에서 계산하지 않게).
실행 (backend 폴더에서): python precompute_reports.py   — 예측·재배치 규칙을 바꾸면 다시 실행
"""
import json
import time

from app.rebalance import BASE_STOCK
from app.report import PRECOMPUTED, compute_report, report_key

out = {}
for window in ("am", "day", "pm"):
    for trucks in (1, 2, 3, 4):
        t = time.time()
        args = (window, BASE_STOCK, trucks, 20, 2, "estimated")
        out[report_key(*args)] = compute_report(*args)
        print(window, trucks, f"{time.time() - t:.0f}s", flush=True)
PRECOMPUTED.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print("저장:", PRECOMPUTED, f"{PRECOMPUTED.stat().st_size / 1e3:.0f}KB")
