"""타슈 선제 재배치 추천 API.

실행: uvicorn app.main:app --host 0.0.0.0 --port 8000
문서: http://<주소>:8000/docs
"""
import base64
import binascii
import secrets
import threading
import time
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from . import config, kma, live, routing, schemas, tashu
from .config import CORS_ORIGINS, DEFAULT_DATE, RISK_THRESHOLD
from .data import WINDOWS, get_store, window_forecast
from .projection import HOURS, project_stock, remaining_frac
from .rebalance import BASE_STOCK, Params, make_plan, reserve_for, simulate, stock_for, window_net
from .report import monthly_report
from .trucks import truck_options

def _keep_warm() -> None:
    """뒤에서 1분마다: 실시간 예측(20분마다 새로)과 타슈 재고(2분마다 새로)를 미리 받아 둔다.
    서버를 다시 켠 직후 첫 접속자가 예측 계산(작은 서버에서 약 30초)을 기다리지 않게."""
    while True:
        try:
            live.live_forecast()
            if tashu.available():
                tashu.current()
        except Exception as e:
            print(f"미리 받기 실패 (다음에 다시): {e}", flush=True)
        time.sleep(60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_store()  # 시작할 때 데이터를 미리 읽어 첫 요청이 느리지 않게
    if live.available():
        live.get_live()
        if config.KEEP_WARM:
            threading.Thread(target=_keep_warm, daemon=True, name="keep-warm").start()
    yield


app = FastAPI(title="타슈 선제 재배치 추천 API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _authorized(header: str) -> bool:
    if not header.lower().startswith("basic "):
        return False
    try:
        user, _, pw = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    same = lambda a, b: secrets.compare_digest(a.encode(), b.encode())  # 한글 비밀번호도 되게 bytes 로 비교
    return same(user, config.APP_USER) & same(pw, config.APP_PASSWORD)


@app.middleware("http")
async def password_gate(request: Request, call_next):
    """APP_PASSWORD 가 있으면 모든 화면·API 에 브라우저 기본 로그인 창(아이디·비밀번호)을 띄운다.
    /api/health 는 서버 상태 확인용이라 열어 둔다."""
    if config.APP_PASSWORD and request.url.path != "/api/health" and not _authorized(request.headers.get("authorization", "")):
        return Response("비밀번호가 필요합니다", status_code=401, media_type="text/plain; charset=utf-8",
                        headers={"WWW-Authenticate": 'Basic realm="tashu", charset="UTF-8"'})
    return await call_next(request)

WindowId = Literal["am", "day", "pm", "all"]
StockMode = Literal["estimated", "uniform"]
LiveStockMode = Literal["live", "estimated", "uniform"]
STOCK_DESC = "estimated: 과거 기록으로 대여소별 재고 추정 / uniform: 모든 대여소 같게"



def parse_date(date: str) -> pd.Timestamp:
    meta = get_store().meta["dates"]
    try:
        d = pd.Timestamp(date).normalize()
    except ValueError:
        raise HTTPException(400, f"날짜 형식이 잘못됐습니다: {date} (예: 2026-10-15)")
    if not (pd.Timestamp(meta["min"]) <= d <= pd.Timestamp(meta["max"])):
        raise HTTPException(404, f"{meta['min']} ~ {meta['max']} 사이 날짜만 조회할 수 있습니다")
    return d


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/meta", response_model=schemas.Meta)
def meta() -> schemas.Meta:
    m = get_store().meta
    return schemas.Meta(
        dates=schemas.DateRange(**m["dates"], default=DEFAULT_DATE),
        windows=[schemas.Window(id=k, label=v[0], start=v[1], end=v[2]) for k, v in WINDOWS.items()],
        model=schemas.ModelInfo(**{k: m["model"][k] for k in ("name", "trained_until", "test_period")}),
        risk_threshold=RISK_THRESHOLD, window_model=get_store().window_model,
    )


@app.get("/api/stations", response_model=list[schemas.Station])
def stations() -> list[schemas.Station]:
    st = get_store().stations
    return [
        schemas.Station(id=r.st, name=r.name, lat=r.lat, lon=r.lon,
                        gu=r.gu if isinstance(r.gu, str) else None,
                        dong=r.dong if isinstance(r.dong, str) else None)
        for r in st.itertuples()
    ]


@app.get("/api/forecast", response_model=schemas.Forecast)
def forecast(
    date: str = Query(DEFAULT_DATE, description="기준일 (YYYY-MM-DD)"),
    window: WindowId = Query("am", description="시간대"),
    threshold: float = Query(RISK_THRESHOLD, gt=0, description="위험 판단 기준 (순유출 대수)"),
) -> schemas.Forecast:
    d = parse_date(date)
    agg = window_forecast(d, window)
    est = stock_for(d, window, Params(), agg.st)
    risk = np.where(agg.pred_net >= threshold, "shortage", np.where(agg.pred_net <= -threshold, "surplus", "normal"))
    items = [
        schemas.ForecastItem(
            id=r.st,
            pred_rentals=round(float(r.pred_rentals), 2),
            pred_returns=round(float(r.pred_returns), 2),
            pred_net=round(float(r.pred_net), 2),
            actual_rentals=int(r.actual_rentals),
            actual_returns=int(r.actual_returns),
            actual_net=int(r.actual_net),
            stock=est.get(r.st) if est else None,
            risk=k,
        )
        for r, k in zip(agg.itertuples(), risk)
    ]
    summary = schemas.ForecastSummary(
        shortage=int((risk == "shortage").sum()),
        surplus=int((risk == "surplus").sum()),
        pred_total_rentals=round(float(agg.pred_rentals.sum()), 1),
        actual_total_rentals=int(agg.actual_rentals.sum()),
    )
    return schemas.Forecast(date=d.date().isoformat(), window=window, threshold=threshold, summary=summary, items=items)


@app.get("/api/stations/{station_id}/hourly", response_model=schemas.StationHourly)
def station_hourly(station_id: str, date: str = Query(DEFAULT_DATE)) -> schemas.StationHourly:
    s = get_store()
    d = parse_date(date)
    row = s.stations[s.stations.st == station_id]
    if row.empty:
        raise HTTPException(404, f"대여소를 찾을 수 없습니다: {station_id}")
    fc = s.forecasts
    sel = fc[(fc.st == station_id) & (fc.date == d)].set_index("hour").reindex(range(24))
    hours = [
        schemas.HourPoint(
            hour=h,
            pred_rentals=round(float(np.nan_to_num(r.pred_rentals)), 2),
            pred_returns=round(float(np.nan_to_num(r.pred_returns)), 2),
            actual_rentals=int(np.nan_to_num(r.rentals)),
            actual_returns=int(np.nan_to_num(r.returns)),
        )
        for h, r in sel.iterrows()
    ]
    return schemas.StationHourly(id=station_id, name=row.iloc[0]["name"], date=d.date().isoformat(), hours=hours)


@app.get("/api/weather", response_model=schemas.Weather)
def weather(date: str = Query(DEFAULT_DATE)) -> schemas.Weather:
    d = parse_date(date)
    w = get_store().weather
    sel = w[w.ts.dt.normalize() == d]
    return schemas.Weather(
        date=d.date().isoformat(),
        hours=[schemas.WeatherHour(hour=r.ts.hour, temp=round(float(r.temp), 1), precip=round(float(r.precip), 1))
               for r in sel.itertuples()],
    )


@app.get("/api/weather/forecast", response_model=schemas.WeatherForecast)
def weather_forecast() -> schemas.WeatherForecast:
    """기상청 단기예보 (실시간, 약 3일치). 모델 입력과 같은 단위·시간대 집계로 돌려준다."""
    if not kma.KMA_API_KEY:
        raise HTTPException(503, "기상청 API 키가 설정되지 않았습니다 (backend/.env 의 KMA_API_KEY)")
    try:
        return schemas.WeatherForecast(**kma.forecast())
    except kma.KmaError as e:
        raise HTTPException(502, str(e)) from None


PlanSource = Literal["ai_safe", "ai", "ai_hourly", "base", "actual"]


@app.get("/api/rebalance", response_model=schemas.Rebalance)
def rebalance(
    date: str = Query(DEFAULT_DATE),
    window: WindowId = Query("am"),
    source: PlanSource = Query("ai_safe", description="ai_safe: AI(넉넉하게) / ai: AI 시간대 모델 / ai_hourly: AI 1시간 모델 / base: 평균 방식 / actual: 실제(상한)"),
    base_stock: int = Query(BASE_STOCK, ge=0, le=50, description="대여소당 평균 재고"),
    trucks: int = Query(2, ge=1, le=10),
    capacity: int = Query(20, ge=1, le=60, description="트럭 1대 적재량"),
    rounds: int = Query(2, ge=1, le=5, description="트럭당 왕복 횟수"),
    stock: StockMode = Query("estimated", description=STOCK_DESC),
) -> schemas.Rebalance:
    d = parse_date(date)
    p = Params(base_stock=base_stock, trucks=trucks, capacity=capacity, rounds=rounds, stock=stock)
    fc = get_store().forecasts
    est = stock_for(d, window, p, fc[fc.date == d].st.unique())
    plan = make_plan(window_net(d, window, source), p, est, reserve_for(d, window, p))
    effect = {"none": simulate(d, window, None, p, est), "plan": simulate(d, window, plan, p, est)}
    return plan_response(d, window, source, p, plan, effect)


@app.get("/api/trucks", response_model=schemas.TruckAdvice)
def trucks(
    date: str = Query(DEFAULT_DATE),
    window: WindowId = Query("am"),
    source: PlanSource = Query("ai_safe"),
    base_stock: int = Query(BASE_STOCK, ge=0, le=50),
    capacity: int = Query(20, ge=1, le=60),
    rounds: int = Query(2, ge=1, le=5),
    stock: StockMode = Query("estimated", description=STOCK_DESC),
) -> schemas.TruckAdvice:
    """필요한 트럭 수 추천 (성과 검증: 트럭 수별 실제로 살린 대여도 함께)."""
    d = parse_date(date)
    p = Params(base_stock=base_stock, capacity=capacity, rounds=rounds, stock=stock)
    fc = get_store().forecasts
    est = stock_for(d, window, p, fc[fc.date == d].st.unique())
    r = truck_options(window_net(d, window, source), p, est, reserve_for(d, window, p), sim=(d, window))
    return schemas.TruckAdvice(date=d.date().isoformat(), window=window, source=source, per_truck=capacity * rounds, **r)


def plan_response(d: pd.Timestamp, window: str, source: str, p: Params, plan, effect: dict) -> schemas.Rebalance:
    st = get_store().stations.set_index("st")

    def ref(i: str) -> schemas.StationRef:
        r = st.loc[i]
        return schemas.StationRef(id=i, name=r["name"], lat=float(r.lat), lon=float(r.lon))

    tasks, route_km, route_min, road = [], [], [], bool(plan.routes)
    for t, route in enumerate(plan.routes):
        # 정류장: 트럭이 들르는 곳 순서 (묶음이면 싣는 곳 여러 개 → 내리는 곳, 또는 싣는 곳 → 내리는 곳 여러 개)
        stop_ids, index = plan.route_stops[t], plan.route_index[t]
        stops = [(st.at[i, "lat"], st.at[i, "lon"]) for i in stop_ids]
        legs = routing.truck_legs(stops)
        road = road and legs is not None
        for k, m in enumerate(route):
            task = schemas.Task(truck=t + 1, seq=k + 1, src=ref(m.src), dst=ref(m.dst), bikes=m.bikes, km=round(m.km, 2))
            a, b = index[k]
            if legs:
                go = legs[a:b]   # 이 작업의 자전거가 실려 가는 구간들 (묶음이면 다른 곳을 거쳐 감)
                task.path = [p for g_i, g in enumerate(go) for p in (g["path"] if g_i == 0 else g["path"][1:])]
                task.road_km, task.road_min = round(sum(g["km"] for g in go), 2), round(sum(g["min"] for g in go), 1)
                # 빈 차 이동: 묶음의 첫 정류장에 들어갈 때만 (앞 묶음의 마지막 곳 → 여기)
                if a and (k == 0 or index[k - 1][1] == a - 1) and a not in [x for x, _ in index[:k]]:
                    back = legs[a - 1]
                    task.approach, task.approach_km = back["path"], round(back["km"], 2)
            tasks.append(task)
        if legs:
            route_km.append(round(sum(g["km"] for g in legs), 1))
            route_min.append(round(sum(g["min"] for g in legs)))
    if not road:   # 한 대라도 길찾기에 실패하면 거리는 모두 직선 기준으로 (트럭끼리 비교가 맞게)
        route_km, route_min = [round(k, 1) for k in plan.route_km], None
    return schemas.Rebalance(
        date=d.date().isoformat(), window=window, source=source,
        params=schemas.RebalanceParams(**p.__dict__, budget=p.budget),
        total_need=plan.total_need, moved=sum(m.bikes for m in plan.moves),
        route_km=route_km, tasks=tasks, route_min=route_min, routing="road" if road else "straight",
        effect={k: schemas.SimResult(**v) for k, v in effect.items()},
    )


@app.get("/api/report", response_model=schemas.Report)
def report(
    window: WindowId = Query("am"),
    base_stock: int = Query(BASE_STOCK, ge=0, le=50),
    trucks: int = Query(2, ge=1, le=10),
    capacity: int = Query(20, ge=1, le=60),
    rounds: int = Query(2, ge=1, le=5),
    stock: StockMode = Query("estimated", description=STOCK_DESC),
) -> schemas.Report:
    """테스트 기간 전체: 재배치 안 함 / 평균 방식 / AI / 실제(상한) 계획의 '놓친 대여' 비교. 첫 호출은 수 초 걸림."""
    return schemas.Report(**monthly_report(window, base_stock, trucks, capacity, rounds, stock))


# ---- 실시간 모드 ----
# 기상청 예보 + 실시간용 모델(이용 기록은 공개 데이터 끝까지)로 오늘 이후 예측.
# 재고: 타슈 Open API 키가 있으면 현재 자전거 수(live), 없으면 과거 기록으로 추정(estimated).
# 실시간 재고가 있을 때 '모자랄 곳': 빌려감 − 재고 − RETURN_IN_TIME × 반납 ≥ 기준.
# 반납이 모두 제때 오지는 않는다(빌리려는 사람이 먼저 오면 못 빌림). 10월 재생으로 실제 못 빌린 대여 합계와
# 가장 잘 맞는 비율이 0.7 (docs/experiments.md). 남을 곳 = 그 반대로 SPARE_MIN 대 이상 여유.
# 기본 기준 1대: 12/4~12/8 실제 재고로 확인 (validate_stock.py). 평일 시작 1시간 전 기준으로 2대보다
# 적중률이 높고(83% vs 77%) 놓친 대여를 두 배로 잡는다(42% vs 21%). 곳이 많아져도 목록은 모자란 순으로 정렬된다.
RETURN_IN_TIME, STOCK_THRESHOLD, SPARE_MIN = 0.7, 1.0, 5.0
LIVE_STOCK_DESC = "live: 타슈 실시간 재고 (기본, 키가 있을 때) / estimated: 과거 기록으로 추정 / uniform: 모두 같게"
LiveWindow = Literal["am", "day", "pm"]
LiveSource = Literal["ai_safe", "ai"]


def live_slot(date: str, window: str) -> tuple[pd.Timestamp, pd.DataFrame]:
    if not live.available():
        raise HTTPException(503, "실시간 모델 파일이 없습니다 (ml/src/export_live.py 실행 필요)")
    try:
        d = pd.Timestamp(date).normalize()
    except ValueError:
        raise HTTPException(400, f"날짜 형식이 잘못됐습니다: {date}")
    sel = live.slot(d, window)
    if sel is None:
        raise HTTPException(404, "날씨 예보가 있는 날짜·시간대만 예측할 수 있습니다 (/api/live/meta 의 slots)")
    return d, sel


def default_live_stock() -> str:
    return "live" if tashu.available() else "estimated"


def live_stock(mode: str | None, d: pd.Timestamp, window: str, p: Params, stations
               ) -> tuple[dict | None, pd.Series | None, str | None]:
    """(대여소별 재고, 빈 거치대 수, 재고 설명). live 가 아니면 빈 거치대 제한 없음.
    live: 타슈 지금 재고에 '시간대 시작까지의 예측 흐름'을 더한 예상 재고 (app/projection.py)."""
    if mode != "live":
        return stock_for(d, window, p, stations), None, None
    try:
        snap = tashu.current()
    except tashu.TashuError as e:
        raise HTTPException(503, str(e))
    stations = pd.Index(stations)
    now_bikes = snap.df.bikes.reindex(stations).fillna(0).astype(int)   # 목록에 없는 대여소는 0대
    cap = snap.capacity.reindex(stations)
    bikes, ahead = project_stock(now_bikes, snap.ts, d, window, live.live_forecast()["pred"])
    room = (cap - bikes).clip(lower=0)                                  # 거치대 크기를 모르면 NaN = 제한 없음
    if ahead > 0:
        basis = f"타슈 {snap.ts:%H:%M} 재고 + 시작까지 {ahead:g}시간 예측 흐름"
    else:
        h0, h1 = HOURS[window]
        left = (h1 - h0) * remaining_frac(live.now(), d, window)
        basis = f"타슈 {snap.ts:%H:%M} 재고 (이미 시작한 시간대: 남은 약 {left:.1f}시간 예측과 비교)"
    return bikes.to_dict(), room, basis


@app.get("/api/live/meta", response_model=schemas.LiveMeta)
def live_meta() -> schemas.LiveMeta:
    if not live.available():
        raise HTTPException(503, "실시간 모델 파일이 없습니다 (ml/src/export_live.py 실행 필요)")
    r = live.live_forecast()
    lm = live.get_live().meta
    return schemas.LiveMeta(
        model=lm["model"], data_until=lm["data_until"],
        weather_source=r["weather"]["source"], weather_base_time=r["weather"]["base_time"],
        slots=[schemas.LiveSlot(**x) for x in live.open_slots()],   # 이미 끝난 시간대는 빼고
        weather=[schemas.ForecastWindow(**w) for w in r["weather"]["windows"]],
        risk_threshold=RISK_THRESHOLD, **stock_meta(),
    )


def stock_meta() -> dict:
    if tashu.available():
        try:
            snap = tashu.current()
            return {"stock_mode": "live", "stock_time": snap.ts.strftime("%Y-%m-%d %H:%M"), "stock_threshold": STOCK_THRESHOLD,
                    "stock_total": int(snap.df.bikes.sum()), "stock_empty": int((snap.df.bikes == 0).sum())}
        except tashu.TashuError:
            pass   # 타슈 API가 안 되면 추정 재고로
    return {"stock_mode": "estimated" if get_store().stock_profile is not None else "assumed"}


@app.get("/api/live/forecast", response_model=schemas.Forecast)
def live_forecast(
    date: str = Query(..., description="예측할 날짜 (YYYY-MM-DD, 예보가 있는 날)"),
    window: LiveWindow = Query("am"),
    threshold: float | None = Query(None, gt=0, description="생략하면 live 재고는 1대, 그 외 RISK_THRESHOLD"),
    stock: LiveStockMode | None = Query(None, description=LIVE_STOCK_DESC),
) -> schemas.Forecast:
    d, sel = live_slot(date, window)
    mode = stock or default_live_stock()
    est, _, basis = live_stock(mode, d, window, Params(stock=mode), sel.index)
    if mode == "live":   # 실제 재고가 있으면 재고까지 보고 판단 (추정 재고는 정확하지 않아 빠져나갈 대수로, docs/experiments.md)
        threshold = threshold or STOCK_THRESHOLD
        s0 = pd.Series(est).reindex(sel.index).fillna(0)
        short = sel.pred_rentals - s0 - RETURN_IN_TIME * sel.pred_returns
        risk = np.where(short >= threshold, "shortage", np.where(-short >= max(SPARE_MIN, threshold), "surplus", "normal"))
    else:
        threshold = threshold or RISK_THRESHOLD
        short = None
        risk = np.where(sel.pred_net >= threshold, "shortage", np.where(sel.pred_net <= -threshold, "surplus", "normal"))
    items = [
        schemas.ForecastItem(id=st, pred_rentals=round(float(r.pred_rentals), 2), pred_returns=round(float(r.pred_returns), 2),
                             pred_net=round(float(r.pred_net), 2), stock=est.get(st) if est else None,
                             shortfall=round(float(short[st]), 2) if short is not None else None, risk=k)
        for (st, r), k in zip(sel.iterrows(), risk)
    ]
    summary = schemas.ForecastSummary(shortage=int((risk == "shortage").sum()), surplus=int((risk == "surplus").sum()),
                                      pred_total_rentals=round(float(sel.pred_rentals.sum()), 1))
    return schemas.Forecast(date=d.date().isoformat(), window=window, threshold=threshold, summary=summary, items=items,
                            stock_basis=basis, risk_basis="stock" if mode == "live" else "flow")


@app.get("/api/live/stations/{station_id}", response_model=schemas.LiveStation)
def live_station(station_id: str) -> schemas.LiveStation:
    if not live.available():
        raise HTTPException(503, "실시간 모델 파일이 없습니다")
    st = get_store().stations
    row = st[st.st == station_id]
    if row.empty:
        raise HTTPException(404, f"대여소를 찾을 수 없습니다: {station_id}")
    p = live.live_forecast()["pred"]
    t_now = live.now()
    p = p[[remaining_frac(t_now, d_, w_) > 0 for d_, w_ in zip(p.date, p.window)]]   # 끝난 시간대는 빼고
    sel = p[p.st == station_id].sort_values(["date", "window"], key=lambda c: c.map({"am": 0, "day": 1, "pm": 2}) if c.name == "window" else c)
    snap = None
    if tashu.available():
        try:
            snap = tashu.current()
        except tashu.TashuError:
            pass   # 재고 없이 예측만 보여 준다
    now = cap = None
    if snap is not None:
        now = int(snap.df.bikes.get(station_id, 0))
        c = snap.capacity.get(station_id)
        cap = int(c) if c is not None and pd.notna(c) else None

    def start_stock(r) -> int | None:
        if now is None:
            return None
        s0, _ = project_stock(pd.Series({station_id: now}), snap.ts, r.date, r.window, sel)
        return int(s0[station_id])

    return schemas.LiveStation(
        id=station_id, name=row.iloc[0]["name"], bikes_now=now, capacity=cap,
        stock_time=snap.ts.strftime("%H:%M") if snap is not None else None,
        slots=[schemas.LiveStationSlot(date=r.date.date().isoformat(), window=r.window, pred_rentals=round(float(r.pred_rentals), 2),
                                       pred_returns=round(float(r.pred_returns), 2), pred_net=round(float(r.pred_net), 2),
                                       pred_net_q70=round(float(r.pred_net_q70), 2), stock_start=start_stock(r))
               for r in sel.itertuples()])


@app.get("/api/live/rebalance", response_model=schemas.Rebalance)
def live_rebalance(
    date: str = Query(...),
    window: LiveWindow = Query("am"),
    source: LiveSource = Query("ai_safe", description="ai_safe: 넉넉하게(70%) / ai: 평균 예측"),
    base_stock: int = Query(BASE_STOCK, ge=0, le=50, description="대여소당 평균 재고 (estimated/uniform 일 때만)"),
    trucks: int = Query(2, ge=1, le=10),
    capacity: int = Query(20, ge=1, le=60),
    rounds: int = Query(2, ge=1, le=5),
    stock: LiveStockMode | None = Query(None, description=LIVE_STOCK_DESC),
) -> schemas.Rebalance:
    """실시간 재배치 추천. 아직 일어나지 않은 일이라 효과 시뮬레이션(effect)은 비어 있다.
    live 재고는 '지금' 자전거 수다. 내일 시간대를 고르면 그 사이 흐름은 반영되지 않는다."""
    d, sel = live_slot(date, window)
    mode = stock or default_live_stock()
    p = Params(base_stock=base_stock, trucks=trucks, capacity=capacity, rounds=rounds, stock=mode)
    need = sel.pred_net_q70 if source == "ai_safe" else sel.pred_net
    s0, room, basis = live_stock(mode, d, window, p, sel.index)
    plan = make_plan((need, sel.pred_net), p, s0, reserve_for(d, window, p), room)
    r = plan_response(d, window, source, p, plan, {})
    r.stock_basis = basis
    return r


@app.get("/api/live/trucks", response_model=schemas.TruckAdvice)
def live_trucks(
    date: str = Query(...),
    window: LiveWindow = Query("am"),
    source: LiveSource = Query("ai_safe"),
    base_stock: int = Query(BASE_STOCK, ge=0, le=50),
    capacity: int = Query(20, ge=1, le=60),
    rounds: int = Query(2, ge=1, le=5),
    stock: LiveStockMode | None = Query(None, description=LIVE_STOCK_DESC),
) -> schemas.TruckAdvice:
    """실시간 필요한 트럭 수 추천: 트럭을 1대씩 늘려 계획해 보고, 더 늘려도 별로 더 못 옮기면 멈춘다."""
    d, sel = live_slot(date, window)
    mode = stock or default_live_stock()
    p = Params(base_stock=base_stock, capacity=capacity, rounds=rounds, stock=mode)
    need = sel.pred_net_q70 if source == "ai_safe" else sel.pred_net
    s0, room, basis = live_stock(mode, d, window, p, sel.index)
    r = truck_options((need, sel.pred_net), p, s0, reserve_for(d, window, p), room)
    return schemas.TruckAdvice(date=d.date().isoformat(), window=window, source=source, per_truck=capacity * rounds,
                               stock_basis=basis, **r)


# 빌드한 화면이 있으면 같은 주소에서 내보낸다 (API 경로보다 뒤에 붙여야 API 가 먼저 잡힌다)
if (config.FRONTEND_DIST / "index.html").exists():
    @app.middleware("http")
    async def asset_cache(request: Request, call_next):
        """빌드 파일(assets/이름-해시.js)은 내용이 바뀌면 이름도 바뀌므로 브라우저에 1년 저장.
        index.html 은 매번 새로 확인 (새 버전을 바로 받게)."""
        response = await call_next(request)
        path = request.url.path
        if response.status_code != 200:
            return response   # 비밀번호 거절(401) 같은 응답은 저장하지 않게
        if path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif not path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
