import type { Forecast, LiveMeta, LiveStation, LiveWindow, Meta, PlanParams, PlanSource, Rebalance, Report, Station, StationHourly, StockMode, TruckAdvice, Weather, WindowId } from './types'

// 백엔드 주소는 .env 의 VITE_API_URL 로 정한다 → 백엔드가 다른 컴퓨터여도 코드 수정 없음
// 배포(빌드)할 때는 서버가 화면도 같이 내보내므로 같은 주소('')를 쓴다
const BASE = (import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? 'http://localhost:8000' : '')).replace(/\/$/, '')

async function get<T>(path: string, params?: object): Promise<T> {
  const url = new URL(BASE + path, window.location.origin)
  Object.entries(params ?? {}).forEach(([k, v]) => url.searchParams.set(k, String(v)))
  const res = await fetch(url)
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail ?? `요청 실패 (${res.status})`)
  }
  return res.json() as Promise<T>
}

// 성과 검증(과거 재생)에는 실시간 재고가 없으므로 추정 재고로 바꿔 보낸다
const replayParams = (p: PlanParams) => ({ ...p, stock: p.stock === 'live' ? 'estimated' : p.stock })

export const api = {
  baseUrl: BASE || window.location.origin,
  meta: () => get<Meta>('/api/meta'),
  stations: () => get<Station[]>('/api/stations'),
  forecast: (date: string, window: WindowId, threshold: number) =>
    get<Forecast>('/api/forecast', { date, window, threshold }),
  stationHourly: (id: string, date: string) => get<StationHourly>(`/api/stations/${id}/hourly`, { date }),
  weather: (date: string) => get<Weather>('/api/weather', { date }),
  rebalance: (date: string, window: WindowId, source: PlanSource, p: PlanParams) =>
    get<Rebalance>('/api/rebalance', { date, window, source, ...replayParams(p) }),
  trucks: (date: string, window: WindowId, source: PlanSource, p: PlanParams) =>
    get<TruckAdvice>('/api/trucks', { date, window, source, ...replayParams(p) }),
  report: (window: WindowId, p: PlanParams) => get<Report>('/api/report', { window, ...replayParams(p) }),
  // 실시간 모드 (기상청 예보 + 실시간용 모델)
  liveMeta: () => get<LiveMeta>('/api/live/meta'),
  liveForecast: (date: string, window: LiveWindow, threshold: number, stock: StockMode) =>
    get<Forecast>('/api/live/forecast', { date, window, threshold, stock }),
  liveStation: (id: string) => get<LiveStation>(`/api/live/stations/${id}`),
  liveRebalance: (date: string, window: LiveWindow, source: PlanSource, p: PlanParams) =>
    get<Rebalance>('/api/live/rebalance', { date, window, source, ...p }),
  liveTrucks: (date: string, window: LiveWindow, source: PlanSource, p: PlanParams) =>
    get<TruckAdvice>('/api/live/trucks', { date, window, source, ...p }),
}
