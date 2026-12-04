import type { Forecast, LiveMeta, TruckAdvice } from '../api/types'
import { RISK_COLOR } from './StationMap'

export interface WeatherBrief {
  temp: number | null
  rain: number        // 시간대 강수 합 (mm)
  snow: number
  pop: number | null  // 최고 강수확률 (%)
}

interface Props {
  live: boolean
  title: string            // 예: 12/5 (금) 출근
  sub: string              // 예: 6~10시
  weather: WeatherBrief
  forecast: Forecast | null
  liveMeta: LiveMeta | null
  threshold: number
  trucks: TruckAdvice | null
  trucksLoading: boolean
  onPlan: () => void
  onRisk: () => void
}

function weatherIcon(w: WeatherBrief): [string, string] {
  if (w.snow >= 0.1) return ['❄️', '눈']
  if (w.rain >= 0.5) return ['🌧️', '비']
  if ((w.pop ?? 0) >= 60 || w.rain >= 0.1) return ['🌦️', '비 올 수 있음']
  return ['☀️', '맑음·흐림']
}

/** 첫 화면 맨 위: 고른 시간대의 결론을 숫자 카드로 (날씨 · 빈 대여소 · 부족 예상 · 추천 트럭) */
export function SummaryBar({ live, title, sub, weather, forecast, liveMeta, threshold, trucks, trucksLoading, onPlan, onRisk }: Props) {
  const [icon, label] = weatherIcon(weather)
  const rec = trucks?.options.find((o) => o.trucks === trucks.recommended)
  const stations = forecast?.items.length ?? 0

  return (
    <section className="summary">
      <div className="summary-title">
        <b>{title}</b>
        <small>{sub}</small>
      </div>

      <div className="scard">
        <div className="slabel">{live ? '날씨 예보' : '날씨'}</div>
        <div className="svalue"><span className="icon">{icon}</span>{weather.temp !== null ? `${weather.temp.toFixed(0)}℃` : '-'}</div>
        <div className="ssub">
          {weather.rain >= 0.1 ? `${label} ${weather.rain.toFixed(1)}mm` : label}
          {weather.pop !== null && weather.pop > 0 ? ` · 강수확률 ${weather.pop}%` : ''}
        </div>
      </div>

      {live ? (
        <div className="scard">
          <div className="slabel">지금 빈 대여소</div>
          <div className="svalue">{liveMeta?.stock_empty != null ? `${liveMeta.stock_empty.toLocaleString()}곳` : '-'}</div>
          <div className="ssub">
            {liveMeta?.stock_time ? `${liveMeta.stock_time.slice(11)} 기준 · 자전거 ${liveMeta.stock_total?.toLocaleString()}대` : '타슈 실시간 재고 없음'}
          </div>
        </div>
      ) : (
        <div className="scard">
          <div className="slabel">예측 대여 (실제)</div>
          <div className="svalue">
            {forecast ? Math.round(forecast.summary.pred_total_rentals).toLocaleString() : '-'}
            {forecast?.summary.actual_total_rentals != null && <small> ({forecast.summary.actual_total_rentals.toLocaleString()})</small>}
          </div>
          <div className="ssub">도시 전체, 괄호는 실제 기록</div>
        </div>
      )}

      <button className="scard click" onClick={onRisk} title="모자랄 곳 목록 보기">
        <div className="slabel">자전거가 모자랄 곳</div>
        <div className="svalue" style={{ color: RISK_COLOR.shortage }}>{forecast ? `${forecast.summary.shortage}곳` : '-'}</div>
        <div className="ssub">
          {threshold}대 이상 모자랄 곳{stations ? ` · 남을 곳 ${forecast?.summary.surplus}곳` : ''}
        </div>
      </button>

      <button className="scard click accent" onClick={onPlan} title="추천 경로 보기">
        <div className="slabel">추천 트럭</div>
        <div className="svalue">{trucksLoading && !trucks ? '…' : trucks ? `${trucks.recommended}대` : '-'}</div>
        <div className="ssub">
          {rec ? `자전거 ${rec.moved}대 옮김 · ${rec.route_km.toFixed(0)}km` : trucksLoading ? '계산 중' : ''}
          {rec?.saved_rentals != null ? ` · 실제로 ${rec.saved_rentals}건 살림` : ''}
        </div>
      </button>
    </section>
  )
}
