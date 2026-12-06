// docs/api.md 와 같은 모양
export type Risk = 'shortage' | 'surplus' | 'normal'
export type WindowId = 'am' | 'day' | 'pm' | 'all'

export interface Station {
  id: string
  name: string
  lat: number
  lon: number
  gu: string | null
  dong: string | null
}

export interface Meta {
  dates: { min: string; max: string; default: string }
  windows: { id: WindowId; label: string; start: number; end: number }[]
  model: { name: string; trained_until: string; test_period: string }
  risk_threshold: number
}

export interface ForecastItem {
  id: string
  pred_rentals: number
  pred_returns: number
  pred_net: number
  actual_rentals: number | null   // 실시간 모드에서는 아직 모름
  actual_returns: number | null
  actual_net: number | null
  stock: number | null   // 시간대 시작 때 재고
  shortfall?: number | null   // 실시간 재고가 있을 때: 모자랄 대수 = 빌려감 − 재고 − 0.7×반납 (음수면 여유)
  risk: Risk
}

export interface Forecast {
  date: string
  window: WindowId
  threshold: number
  summary: { shortage: number; surplus: number; pred_total_rentals: number; actual_total_rentals: number | null }
  items: ForecastItem[]
  stock_basis?: string | null   // 재고 숫자가 무엇인지 (실시간: 타슈 재고 + 예측 흐름)
  risk_basis?: 'flow' | 'stock'  // flow: 빠져나갈 대수로 판단 / stock: 실제 재고까지 보고 판단
}

export interface StationHourly {
  id: string
  name: string
  date: string
  hours: { hour: number; pred_rentals: number; pred_returns: number; actual_rentals: number; actual_returns: number }[]
}

export interface Weather {
  date: string
  hours: { hour: number; temp: number; precip: number }[]
}

// ---- 재배치 ----
export type PlanSource = 'ai_safe' | 'ai' | 'ai_hourly' | 'base' | 'actual'
export type ReportKey = 'none' | PlanSource

export type StockMode = 'live' | 'estimated' | 'uniform'

export interface PlanParams {
  base_stock: number   // 대여소당 평균 재고
  trucks: number
  capacity: number
  rounds: number
  stock: StockMode     // live: 타슈 실시간 재고(실시간 모드만) / estimated: 과거 기록으로 추정 / uniform: 모두 같게
}

export interface StationRef {
  id: string
  name: string
  lat: number
  lon: number
}

export interface Task {
  truck: number
  seq: number
  src: StationRef
  dst: StationRef
  bikes: number
  km: number                 // 직선거리
  path?: [number, number][] | null       // 싣고 가는 도로 경로 (길찾기 실패 시 없음)
  road_km?: number | null
  road_min?: number | null               // 예상 시간 (실시간 교통 미반영)
  approach?: [number, number][] | null   // 앞 작업의 내린 곳 → 이 싣는 곳 (빈 차 이동)
  approach_km?: number | null
}

export interface SimResult {
  lost_rentals: number
  empty_stations: number
  total_rentals: number
  moved: number
}

export interface Rebalance {
  date: string
  window: WindowId
  source: PlanSource
  params: PlanParams & { buffer: number; budget: number }
  total_need: number
  moved: number
  route_km: number[]
  tasks: Task[]
  effect: { none?: SimResult; plan?: SimResult }   // 실시간 모드에서는 비어 있음
  stock_basis?: string | null
  route_min?: number[] | null       // 트럭별 예상 운전 시간(분), 도로 경로일 때
  routing?: 'road' | 'straight'     // road: 실제 도로(OSRM) / straight: 직선
}

export interface TruckOption {
  trucks: number
  moved: number          // 계획상 옮기는 대수
  gain: number           // 1대 줄였을 때보다 더 옮기는 대수
  total_need: number
  route_km: number
  saved_rentals: number | null   // 성과 검증에서만: 실제 기록으로 살린 대여
}

export interface TruckAdvice {
  date: string
  window: WindowId
  source: PlanSource
  recommended: number
  per_truck: number      // 트럭 1대 작업량 (적재량 × 왕복)
  options: TruckOption[]
  lost_without: number | null
  stock_basis: string | null
}

export interface ReportItem {
  lost_rentals: number
  saved_rentals: number
  saved_pct: number
  moved: number
  saved_per_bike: number
  route_km: number
}

export interface Report {
  window: WindowId
  params: PlanParams & { buffer: number; budget: number }
  days: number
  total_rentals: number
  summary: Record<ReportKey, ReportItem>
  daily: ({ date: string } & Record<ReportKey, number>)[]
}

// ---- 실시간 모드 ----
export type Mode = 'live' | 'replay'
export type LiveWindow = 'am' | 'day' | 'pm'

export interface WeatherWindow {
  date: string
  window: LiveWindow
  temp: number
  feels_like: number | null
  precip: number
  precip_max: number
  snowfall: number
  humidity: number
  wind: number
  pop_max: number | null
}

export interface LiveMeta {
  model: string
  data_until: string
  weather_source: string
  weather_base_time: string
  slots: { date: string; window: LiveWindow }[]
  weather: WeatherWindow[]
  risk_threshold: number
  stock_mode: 'assumed' | 'estimated' | 'live'
  stock_time?: string | null    // live 일 때 재고를 받은 시각
  stock_total?: number | null
  stock_empty?: number | null
  stock_threshold?: number | null   // 실시간 재고로 판단할 때 기본 기준
}

export interface LiveStation {
  id: string
  name: string
  slots: {
    date: string; window: LiveWindow; pred_rentals: number; pred_returns: number; pred_net: number; pred_net_q70: number
    stock_start: number | null   // 시간대 시작 때 예상 재고
  }[]
  bikes_now: number | null       // 타슈 지금 자전거 수
  capacity: number | null        // 거치대 크기
  stock_time: string | null
}
