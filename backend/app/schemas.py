"""API 응답 모양 (docs/api.md 와 일치). FastAPI가 이걸로 /docs 문서를 자동 생성한다."""
from typing import Literal

from pydantic import BaseModel

Risk = Literal["shortage", "surplus", "normal"]


class Station(BaseModel):
    id: str
    name: str
    lat: float
    lon: float
    gu: str | None = None
    dong: str | None = None


class Window(BaseModel):
    id: str
    label: str
    start: int
    end: int


class DateRange(BaseModel):
    min: str
    max: str
    default: str


class ModelInfo(BaseModel):
    name: str
    trained_until: str
    test_period: str


class Meta(BaseModel):
    dates: DateRange
    windows: list[Window]
    model: ModelInfo
    risk_threshold: float
    window_model: str = ""   # 성과 검증에 쓰는 시간대 모델: live(실시간과 같은 조건) / recent(어제 기록 사용)


class ForecastItem(BaseModel):
    id: str
    pred_rentals: float
    pred_returns: float
    pred_net: float
    actual_rentals: int | None = None   # 실시간 모드에서는 아직 모름
    actual_returns: int | None = None
    actual_net: int | None = None
    stock: int | None = None            # 시간대 시작 때 재고 (실시간: 타슈 재고 + 예측 흐름, 성과 검증: 추정)
    shortfall: float | None = None      # 실시간 재고가 있을 때: 모자랄 대수 = 빌려감 − 재고 − 0.7×반납 (음수면 여유)
    risk: Risk


class ForecastSummary(BaseModel):
    shortage: int
    surplus: int
    pred_total_rentals: float
    actual_total_rentals: int | None = None


class Forecast(BaseModel):
    date: str
    window: str
    threshold: float
    summary: ForecastSummary
    items: list[ForecastItem]
    stock_basis: str | None = None   # 재고 숫자가 무엇인지 (실시간: 타슈 재고 + 예측 흐름)
    risk_basis: str = "flow"         # flow: 빠져나갈 대수로 판단 / stock: 실제 재고까지 보고 판단


class HourPoint(BaseModel):
    hour: int
    pred_rentals: float
    pred_returns: float
    actual_rentals: int
    actual_returns: int


class StationHourly(BaseModel):
    id: str
    name: str
    date: str
    hours: list[HourPoint]


class WeatherHour(BaseModel):
    hour: int
    temp: float
    precip: float


class Weather(BaseModel):
    date: str
    hours: list[WeatherHour]


class ForecastHour(BaseModel):
    ts: str
    temp: float
    feels_like: float | None
    precip: float
    snowfall: float
    humidity: float
    wind: float           # km/h (모델 학습 단위)
    pop: float | None     # 강수확률 %


class ForecastWindow(BaseModel):
    date: str
    window: str
    temp: float
    feels_like: float | None
    precip: float
    precip_max: float
    snowfall: float
    humidity: float
    wind: float
    pop_max: float | None


class WeatherForecast(BaseModel):
    source: str
    base_time: str
    grid: dict[str, int]
    hours: list[ForecastHour]
    windows: list[ForecastWindow]


# ---- 재배치 ----
class StationRef(BaseModel):
    id: str
    name: str
    lat: float
    lon: float


class Task(BaseModel):
    truck: int
    seq: int
    src: StationRef
    dst: StationRef
    bikes: int
    km: float                                  # 직선거리
    path: list[list[float]] | None = None      # 싣고 가는 도로 경로 [[lat, lon], …] (길찾기 실패 시 없음)
    road_km: float | None = None
    road_min: float | None = None              # 예상 시간 (실시간 교통 미반영)
    approach: list[list[float]] | None = None  # 앞 작업의 내린 곳 → 이 싣는 곳 (빈 차 이동)
    approach_km: float | None = None


class SimResult(BaseModel):
    lost_rentals: int
    empty_stations: int
    total_rentals: int
    moved: int


class RebalanceParams(BaseModel):
    base_stock: int
    trucks: int
    capacity: int
    rounds: int
    buffer: int
    stock: str
    budget: int


class Rebalance(BaseModel):
    date: str
    window: str
    source: str
    params: RebalanceParams
    total_need: int
    moved: int
    route_km: list[float]
    tasks: list[Task]
    effect: dict[str, SimResult]   # none(재배치 안 함) / plan(이 계획)
    route_min: list[float] | None = None   # 트럭별 예상 운전 시간 (도로 경로일 때)
    routing: str = "straight"              # road: 실제 도로(OSRM) / straight: 직선
    stock_basis: str | None = None


class ReportItem(BaseModel):
    lost_rentals: int
    saved_rentals: int
    saved_pct: float
    moved: int
    saved_per_bike: float
    route_km: float


class Report(BaseModel):
    window: str
    params: RebalanceParams
    days: int
    total_rentals: int
    summary: dict[str, ReportItem]
    daily: list[dict[str, int | str]]


# ---- 실시간 모드 ----
class LiveSlot(BaseModel):
    date: str
    window: str


class LiveMeta(BaseModel):
    model: str
    data_until: str          # 사용한 이용 기록의 끝 (공개 데이터)
    weather_source: str
    weather_base_time: str
    slots: list[LiveSlot]    # 예보가 있는 날짜·시간대
    weather: list[ForecastWindow]
    risk_threshold: float
    stock_mode: str          # live: 타슈 실시간 재고 / estimated: 과거 기록으로 추정 / assumed: 가정값
    stock_time: str | None = None    # live 일 때 재고를 받은 시각
    stock_total: int | None = None   # live 일 때 전체 자전거 수
    stock_empty: int | None = None   # live 일 때 빈 대여소 수
    stock_threshold: float | None = None   # live 재고일 때 '모자랄 곳' 기본 기준 (모자랄 대수)


class LiveStationSlot(BaseModel):
    date: str
    window: str
    pred_rentals: float
    pred_returns: float
    pred_net: float
    pred_net_q70: float
    stock_start: int | None = None   # 시간대 시작 때 예상 재고 (타슈 지금 재고 + 예측 흐름)


class LiveStation(BaseModel):
    id: str
    name: str
    slots: list[LiveStationSlot]
    bikes_now: int | None = None     # 타슈 지금 자전거 수 (키가 있을 때)
    capacity: int | None = None      # 거치대 크기
    stock_time: str | None = None    # 재고를 받은 시각


class TruckOption(BaseModel):
    trucks: int
    moved: int                       # 계획상 옮기는 대수
    gain: int                        # 1대 줄였을 때보다 더 옮기는 대수
    total_need: int
    route_km: float
    saved_rentals: int | None = None   # 성과 검증에서만: 실제 기록으로 살린 대여


class TruckAdvice(BaseModel):
    date: str
    window: str
    source: str
    recommended: int
    per_truck: int                   # 트럭 1대 작업량 (적재량 × 왕복)
    options: list[TruckOption]
    lost_without: int | None = None  # 성과 검증에서만: 재배치 안 했을 때 놓친 대여
    stock_basis: str | None = None

