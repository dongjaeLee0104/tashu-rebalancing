import type { Forecast, LiveMeta, LiveStation, LiveWindow, Meta, PlanParams, PlanSource, Rebalance, Report, Station, StationHourly, Weather, WindowId } from './types'

// 백엔드 주소는 .env 의 VITE_API_URL 로만 정한다 → 백엔드가 다른 컴퓨터여도 코드 수정 없음
const BASE = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')

async function get<T>(path: string, params?: Record<string, string | number>): Promise<T> {
  const url = new URL(BASE + path)
  Object.entries(params ?? {}).forEach(([k, v]) => url.searchParams.set(k, String(v)))
  const res = await fetch(url)
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail ?? `요청 실패 (${res.status})`)
  }
  return res.json() as Promise<T>
}

export const api = {
  baseUrl: BASE,
  meta: () => get<Meta>('/api/meta'),
  stations: () => get<Station[]>('/api/stations'),
  forecast: (date: string, window: WindowId, threshold: number) =>
    get<Forecast>('/api/forecast', { date, window, threshold }),
  stationHourly: (id: string, date: string) => get<StationHourly>(`/api/stations/${id}/hourly`, { date }),
  weather: (date: string) => get<Weather>('/api/weather', { date }),
  rebalance: (date: string, window: WindowId, source: PlanSource, p: PlanParams) =>
    get<Rebalance>('/api/rebalance', { date, window, source, ...p }),
  report: (window: WindowId, p: PlanParams) => get<Report>('/api/report', { window, ...p }),
  // 실시간 모드 (기상청 예보 + 실시간용 모델)
  liveMeta: () => get<LiveMeta>('/api/live/meta'),
  liveForecast: (date: string, window: LiveWindow, threshold: number) =>
    get<Forecast>('/api/live/forecast', { date, window, threshold }),
  liveStation: (id: string) => get<LiveStation>(`/api/live/stations/${id}`),
  liveRebalance: (date: string, window: LiveWindow, source: PlanSource, p: PlanParams) =>
    get<Rebalance>('/api/live/rebalance', { date, window, source, ...p }),
}
