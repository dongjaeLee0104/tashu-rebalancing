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


class ForecastItem(BaseModel):
    id: str
    pred_rentals: float
    pred_returns: float
    pred_net: float
    actual_rentals: int | None = None   # 실시간 모드에서는 아직 모름
    actual_returns: int | None = None
    actual_net: int | None = None
    stock: int | None = None            # 시간대 시작 때 추정 재고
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
    km: float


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


class LiveStationSlot(BaseModel):
    date: str
    window: str
    pred_rentals: float
    pred_returns: float
    pred_net: float
    pred_net_q70: float


class LiveStation(BaseModel):
    id: str
    name: str
    slots: list[LiveStationSlot]
