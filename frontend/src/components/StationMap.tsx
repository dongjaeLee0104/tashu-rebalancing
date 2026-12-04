import 'leaflet/dist/leaflet.css'
import { useEffect } from 'react'
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from 'react-leaflet'
import type { ForecastItem, Risk, Station, Task } from '../api/types'
import { TRUCK_COLORS } from './PlanPanel'

export const RISK_COLOR: Record<Risk, string> = {
  shortage: '#d9480f',
  surplus: '#1971c2',
  normal: '#adb5bd',
}
export const RISK_LABEL: Record<Risk, string> = {
  shortage: '모자랄 곳',
  surplus: '남을 곳',
  normal: '보통',
}

interface Props {
  stations: Station[]
  items: Map<string, ForecastItem>
  showActual: boolean
  threshold: number
  selected: string | null
  onSelect: (id: string) => void
  tasks?: Task[]
}

const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))

function riskOf(net: number, threshold: number): Risk {
  return net >= threshold ? 'shortage' : net <= -threshold ? 'surplus' : 'normal'
}

function FlyTo({ station }: { station?: Station }) {
  const map = useMap()
  useEffect(() => {
    if (station) map.flyTo([station.lat, station.lon], Math.max(map.getZoom(), 14), { duration: 0.6 })
  }, [station, map])
  return null
}

export function StationMap({ stations, items, showActual, threshold, selected, onSelect, tasks }: Props) {
  const planMode = !!tasks
  // 보통 → 위험 순서로 그려서 위험 대여소가 위에 보이게
  const rows = stations
    .map((s) => {
      const it = items.get(s.id)
      // 실시간 재고가 있으면 백엔드가 재고까지 보고 정한 판단(shortfall, risk)을 쓴다
      if (it && !showActual && it.shortfall != null) return { s, it, net: it.shortfall, risk: it.risk }
      const net = it ? (showActual && it.actual_net !== null ? it.actual_net : it.pred_net) : 0
      return { s, it, net, risk: riskOf(net, threshold) }
    })
    .sort((a, b) => Math.abs(a.net) - Math.abs(b.net))

  return (
    <MapContainer center={[36.35, 127.385]} zoom={12} className="map" preferCanvas>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <FlyTo station={stations.find((s) => s.id === selected)} />
      {rows.map(({ s, it, net, risk }) => (
        <CircleMarker
          key={s.id}
          center={[s.lat, s.lon]}
          radius={risk === 'normal' ? 3 : Math.min(4 + Math.abs(net) * 0.8, 16)}
          pathOptions={{
            color: s.id === selected ? '#000' : RISK_COLOR[risk],
            weight: s.id === selected ? 3 : 1,
            fillColor: RISK_COLOR[risk],
            fillOpacity: planMode ? 0.25 : risk === 'normal' ? 0.4 : 0.75,
            opacity: planMode ? 0.4 : 1,
          }}
          eventHandlers={{ click: () => onSelect(s.id) }}
        >
          <Tooltip>
            <b>{s.name}</b>
            <br />
            {it?.shortfall != null && !showActual
              ? (net >= 0.5 ? `${Math.round(net)}대 모자람 (재고·반납을 다 써도)` : `여유 ${Math.round(-net)}대`)
              : `${showActual ? '실제로 ' : ''}${Math.abs(net) < 0.5 ? '거의 그대로' : net > 0 ? `${Math.round(net)}대 빠져나감` : `${Math.round(-net)}대 쌓임`}`}
            {it && (
              <>
                <br />
                빌려감 {fmt(showActual && it.actual_rentals !== null ? it.actual_rentals : it.pred_rentals)} · 반납{' '}
                {fmt(showActual && it.actual_returns !== null ? it.actual_returns : it.pred_returns)}
                {it.stock !== null && <> · 재고 {it.stock}대</>}
              </>
            )}
          </Tooltip>
        </CircleMarker>
      ))}
      {tasks?.map((t) => {
        const color = TRUCK_COLORS[(t.truck - 1) % TRUCK_COLORS.length]
        return (
          <Polyline key={`${t.truck}-${t.seq}`} positions={[[t.src.lat, t.src.lon], [t.dst.lat, t.dst.lon]]}
            pathOptions={{ color, weight: 2 + Math.min(t.bikes, 10) * 0.4, opacity: 0.85, dashArray: '6 4' }}>
            <Tooltip sticky>
              트럭 {t.truck}호 {t.seq}번째: {t.src.name} → {t.dst.name} <b>{t.bikes}대</b>
            </Tooltip>
          </Polyline>
        )
      })}
      {tasks?.flatMap((t) => {
        const color = TRUCK_COLORS[(t.truck - 1) % TRUCK_COLORS.length]
        return [
          <CircleMarker key={`s-${t.truck}-${t.seq}`} center={[t.src.lat, t.src.lon]} radius={5}
            pathOptions={{ color, fillColor: '#fff', fillOpacity: 1, weight: 2 }}>
            <Tooltip>싣는 곳: {t.src.name} ({t.bikes}대)</Tooltip>
          </CircleMarker>,
          <CircleMarker key={`d-${t.truck}-${t.seq}`} center={[t.dst.lat, t.dst.lon]} radius={6}
            pathOptions={{ color, fillColor: color, fillOpacity: 1, weight: 2 }}>
            <Tooltip>내리는 곳: {t.dst.name} ({t.bikes}대)</Tooltip>
          </CircleMarker>,
        ]
      })}
    </MapContainer>
  )
}
