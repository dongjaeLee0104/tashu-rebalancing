"""시간대 시작 때 재고 예상 (지금 재고 + 그때까지 예측 흐름)."""
import pandas as pd

from app.projection import project_stock

BIKES = pd.Series({"A": 5, "B": 0, "C": 10})
PRED = pd.DataFrame([
    {"st": s, "date": pd.Timestamp("2026-12-04"), "window": w, "pred_net": v}
    for w, vals in (("day", {"A": 3.0, "B": -6.0, "C": 0.0}), ("pm", {"A": 4.0, "B": -2.0, "C": 20.0}))
    for s, v in vals.items()
])


def test_partial_and_full_windows():
    # 13시 → 다음날 출근(6시): 낮 남은 3/6 + 퇴근 전체, 밤은 0
    out, ahead = project_stock(BIKES, pd.Timestamp("2026-12-04 13:00"), pd.Timestamp("2026-12-05"), "am", PRED)
    assert ahead == 17.0
    assert out["A"] == 0 and out["B"] == 5 and out["C"] == 0      # A: 5−1.5−4 → 0, B: 0+3+2, C: 10−20 → 0


def test_started_window():
    out, ahead = project_stock(BIKES, pd.Timestamp("2026-12-04 17:00"), pd.Timestamp("2026-12-04"), "pm", PRED)
    assert ahead == 0 and out.to_dict() == BIKES.to_dict()        # 이미 시작한 시간대는 지금 재고


def test_timezone_aware_now():
    now = pd.Timestamp("2026-12-04 13:00", tz="Asia/Seoul")
    a, _ = project_stock(BIKES, now, pd.Timestamp("2026-12-04"), "pm", PRED)
    b, _ = project_stock(BIKES, now.tz_localize(None), pd.Timestamp("2026-12-04"), "pm", PRED)
    assert a.equals(b) and a["B"] == 3                            # 낮 남은 절반: 0 + 3
