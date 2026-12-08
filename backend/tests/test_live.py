"""실시간 모드 테스트. 날씨는 네트워크 대신 고정값으로 바꿔서 확인한다."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import live, tashu
from app.main import app

pytestmark = pytest.mark.skipif(not live.available(), reason="실시간 모델 파일 없음")

DATES = ["2026-12-04", "2026-12-05"]


@pytest.fixture(autouse=True)
def fake_weather(monkeypatch):
    rows = [{"date": d, "window": w, "temp": 5.0, "feels_like": 3.0, "precip": 10.0 if d == DATES[1] else 0.0,
             "precip_max": 3.0 if d == DATES[1] else 0.0, "snowfall": 0.0, "humidity": 60.0, "wind": 8.0, "pop_max": 30.0}
            for d in DATES for w in ("am", "day", "pm")]
    monkeypatch.setattr(live, "weather_forecast", lambda: {"source": "테스트", "base_time": "2026-12-03 23:00", "windows": rows})
    monkeypatch.setattr(tashu, "available", lambda: False)   # 기본은 타슈 API 없이 (네트워크 안 씀)
    monkeypatch.setattr(live, "now", lambda: pd.Timestamp("2026-12-03 23:00", tz="Asia/Seoul").to_pydatetime())   # 예보 발표 직후
    live._cache.clear()
    yield
    live._cache.clear()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_meta(client):
    m = client.get("/api/live/meta").json()
    assert m["weather_source"] == "테스트" and m["stock_mode"] == "estimated"
    assert {(s["date"], s["window"]) for s in m["slots"]} == {(d, w) for d in DATES for w in ("am", "day", "pm")}


def test_forecast_and_rain(client):
    sunny = client.get("/api/live/forecast", params={"date": DATES[0], "window": "am"}).json()
    rainy = client.get("/api/live/forecast", params={"date": DATES[1], "window": "am"}).json()
    assert len(sunny["items"]) > 1000 and sunny["items"][0]["actual_rentals"] is None
    assert rainy["summary"]["pred_total_rentals"] < sunny["summary"]["pred_total_rentals"]   # 비 오면 대여 감소


def test_station_and_rebalance(client):
    sid = client.get("/api/live/forecast", params={"date": DATES[0], "window": "am"}).json()["items"][0]["id"]
    st = client.get(f"/api/live/stations/{sid}").json()
    assert len(st["slots"]) == 6
    r = client.get("/api/live/rebalance", params={"date": DATES[0], "window": "am", "trucks": 2}).json()
    assert 0 < r["moved"] <= r["params"]["budget"] and r["effect"] == {}


def fake_snapshot(sel: pd.DataFrame) -> tashu.Snapshot:
    """보낼 곳(순유입 예측)은 10대·거치대 10, 나머지는 0대·거치대 1 → 어디도 1대 넘게 받으면 안 된다."""
    give = sel.pred_net <= -1
    df = pd.DataFrame({"bikes": give.map({True: 10, False: 0}), "capacity": give.map({True: 10.0, False: 1.0}),
                       "name": "x", "lat": 36.35, "lon": 127.38}, index=sel.index)
    return tashu.Snapshot(pd.Timestamp("2026-12-04 05:30", tz="Asia/Seoul").to_pydatetime(), df)


def test_live_stock(client, monkeypatch):
    sel = live.slot(pd.Timestamp(DATES[0]), "am")
    snap = fake_snapshot(sel)
    monkeypatch.setattr(tashu, "available", lambda: True)
    monkeypatch.setattr(tashu, "current", lambda: snap)
    m = client.get("/api/live/meta").json()
    assert m["stock_mode"] == "live" and m["stock_time"] == "2026-12-04 05:30" and m["stock_total"] == int(snap.df.bikes.sum())
    f = client.get("/api/live/forecast", params={"date": DATES[0], "window": "am"}).json()
    assert {i["id"]: i["stock"] for i in f["items"]} == snap.stock
    assert f["risk_basis"] == "stock" and f["threshold"] == 1.0
    for i in f["items"]:                                      # 모자랄 곳 = 빌려감 − 재고 − 0.7×반납 ≥ 1
        v = i["pred_rentals"] - i["stock"] - 0.7 * i["pred_returns"]
        assert abs(i["shortfall"] - v) < 0.02
        if abs(v - 1) > 0.02:                                 # 응답은 소수 둘째 자리로 반올림되므로 경계값은 건너뜀
            assert (i["risk"] == "shortage") == (v >= 1)
    r = client.get("/api/live/rebalance", params={"date": DATES[0], "window": "am", "trucks": 4}).json()
    assert r["params"]["stock"] == "live" and r["moved"] > 0
    got = pd.DataFrame([{"dst": t["dst"]["id"], "bikes": t["bikes"]} for t in r["tasks"]]).groupby("dst").bikes.sum()
    assert got.max() <= 1                                     # 빈 거치대(1)보다 많이 채우지 않음


def test_live_trucks(client, monkeypatch):
    sel = live.slot(pd.Timestamp(DATES[0]), "pm")
    snap = fake_snapshot(sel)
    monkeypatch.setattr(tashu, "available", lambda: True)
    monkeypatch.setattr(tashu, "current", lambda: snap)
    r = client.get("/api/live/trucks", params={"date": DATES[0], "window": "pm"}).json()
    moved = [o["moved"] for o in r["options"]]
    assert len(moved) == 6 and moved == sorted(moved) and 1 <= r["recommended"] <= 6
    assert r["stock_basis"].startswith("타슈 05:30 재고")      # 05:30 → 16시: 낮 시간대 흐름까지 반영
    assert r["options"][0]["saved_rentals"] is None


def test_live_stock_error(client, monkeypatch):
    def boom():
        raise tashu.TashuError("타슈 API 호출 실패: URLError")
    monkeypatch.setattr(tashu, "available", lambda: True)
    monkeypatch.setattr(tashu, "current", boom)
    assert client.get("/api/live/meta").json()["stock_mode"] == "estimated"     # 화면은 추정 재고로 계속
    r = client.get("/api/live/rebalance", params={"date": DATES[0], "window": "am", "stock": "live"})
    assert r.status_code == 503
    assert client.get("/api/live/rebalance", params={"date": DATES[0], "window": "am", "stock": "estimated"}).status_code == 200


def test_out_of_range(client):
    assert client.get("/api/live/forecast", params={"date": "2026-12-20", "window": "am"}).status_code == 404
    assert client.get("/api/live/forecast", params={"date": DATES[0], "window": "all"}).status_code == 422


def test_matches_training(monkeypatch):
    """백엔드 피처 계산이 학습 때(ml)와 같은지: 10월 예측을 다시 계산해 비교 (ml 결과 파일이 있을 때만)."""
    from pathlib import Path
    ref_path = Path(__file__).resolve().parents[2] / "ml" / "models" / "window_fc_live.parquet"
    w_path = Path(__file__).resolve().parents[2] / "ml" / "data" / "processed" / "weather_fc_d1.parquet"
    if not ref_path.exists() or not w_path.exists():
        pytest.skip("ml 결과 파일 없음")
    w = pd.read_parquet(w_path)
    w["date"], h = w.ts.dt.normalize(), w.ts.dt.hour
    rows = []
    for win, (s, e) in live.WINDOWS.items():
        x = w[(h >= s) & (h < e)].groupby("date").agg(temp=("temp", "mean"), feels_like=("feels_like", "mean"),
                                                      precip=("precip", "sum"), precip_max=("precip", "max"),
                                                      snowfall=("snowfall", "sum"), humidity=("humidity", "mean"),
                                                      wind=("wind", "mean")).reset_index()
        rows.append(x.assign(window=win))
    weather = pd.concat(rows)
    d = pd.Timestamp("2026-10-15")
    p = live.predict(live.build_features([d], weather[weather.date == d]))
    ref = pd.read_parquet(ref_path)
    m = p.merge(ref, on=["st", "date", "window"], suffixes=("", "_ml"))
    assert len(m) > 3000
    assert (m.pred_net - m.pred_net_ml).abs().max() < 1e-3


def test_forecast_computed_once(monkeypatch):
    """동시에 여러 요청이 와도 실시간 예측 계산은 한 번만, 오래되면 지난 값을 주고 뒤에서 새로 계산."""
    import threading
    import time as _time
    from app import live as lv

    calls = []

    def slow():
        calls.append(1)
        _time.sleep(0.3)
        return {"n": len(calls)}

    monkeypatch.setattr(lv, "_compute", slow)
    monkeypatch.setattr(lv, "_cache", {})
    out = []
    ts = [threading.Thread(target=lambda: out.append(lv.live_forecast())) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(calls) == 1 and all(o == {"n": 1} for o in out)

    lv._cache["live"] = (_time.time() - lv.CACHE_SEC - 1, {"n": 1})   # 오래된 예측
    assert lv.live_forecast() == {"n": 1}                               # 기다리지 않고 지난 값
    for _ in range(50):
        if lv._cache["live"][1] == {"n": 2}:
            break
        _time.sleep(0.05)
    assert lv._cache["live"][1] == {"n": 2} and len(calls) == 2


def test_stock_stale_returned_then_refreshed(monkeypatch):
    """2분이 지난 재고: 기다리지 않고 이전 재고를 돌려주고, 뒤에서 새로 받는다."""
    import time as _time
    from app import tashu as tm
    calls = []
    monkeypatch.setattr(tm, "fetch", lambda: calls.append(1) or "new")
    monkeypatch.setattr(tm, "_cache", (_time.time() - tm.CACHE_SEC - 1, "old"))
    assert tm.current() == "old"
    for _ in range(50):
        if tm._cache[1] == "new":
            break
        _time.sleep(0.05)
    assert tm._cache[1] == "new" and calls == [1]
    # 너무 오래된 재고(10분 넘음)는 새로 받을 때까지 기다린다
    monkeypatch.setattr(tm, "_cache", (_time.time() - tm.STALE_OK_SEC - 1, "old"))
    assert tm.current() == "new"


def test_remaining_frac():
    from app.projection import remaining_frac
    d = pd.Timestamp("2026-12-04")
    assert remaining_frac(pd.Timestamp("2026-12-04 05:00"), d, "am") == 1.0     # 시작 전
    assert remaining_frac(pd.Timestamp("2026-12-04 08:00"), d, "am") == 0.5     # 출근 6~10시 중 8시: 절반 남음
    assert remaining_frac(pd.Timestamp("2026-12-04 10:00"), d, "am") == 0.0     # 끝남


def test_ended_slots_hidden_and_started_slot_scaled(client, monkeypatch):
    full = live.slot(pd.Timestamp(DATES[0]), "day")
    monkeypatch.setattr(live, "now", lambda: pd.Timestamp(f"{DATES[0]} 13:00", tz="Asia/Seoul").to_pydatetime())
    m = client.get("/api/live/meta").json()
    slots = {(s["date"], s["window"]) for s in m["slots"]}
    assert (DATES[0], "am") not in slots and (DATES[0], "day") in slots      # 출근은 끝났고 낮은 진행 중
    assert client.get("/api/live/forecast", params={"date": DATES[0], "window": "am"}).status_code == 404
    half = live.slot(pd.Timestamp(DATES[0]), "day")                          # 낮 10~16시 중 13시: 절반 남음
    assert half.attrs["remaining"] == 0.5
    assert abs(half.pred_rentals.sum() - full.pred_rentals.sum() / 2) < 1e-6
