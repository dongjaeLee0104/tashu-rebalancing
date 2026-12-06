import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect } from 'react'
import { CircleMarker, MapContainer, Marker, Polyline, TileLayer, Tooltip, useMap, useMapEvents } from 'react-leaflet'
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
  onClear?: () => void   // 지도 빈 곳을 누르면 고른 대여소 표시를 지운다
}

const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1))

type LatLon = [number, number]

/** 경로 중간 지점과 그곳의 진행 방향(도, 북쪽 0 시계방향) — 방향 화살표용 */
function midArrow(path: LatLon[]): { at: LatLon; deg: number } | null {
  if (path.length < 2) return null
  const seg = path.slice(1).map((p, i) => Math.hypot(p[0] - path[i][0], (p[1] - path[i][1]) * Math.cos((p[0] * Math.PI) / 180)))
  const half = seg.reduce((a, b) => a + b, 0) / 2
  let acc = 0
  for (let i = 0; i < seg.length; i++) {
    if (acc + seg[i] >= half && seg[i] > 0) {
      const f = (half - acc) / seg[i]
      const [a, b] = [path[i], path[i + 1]]
      const at: LatLon = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]
      const deg = (Math.atan2((b[1] - a[1]) * Math.cos((a[0] * Math.PI) / 180), b[0] - a[0]) * 180) / Math.PI
      return { at, deg }
    }
    acc += seg[i]
  }
  return null
}

const arrowIcon = (color: string, deg: number) =>
  L.divIcon({ className: 'route-arrow', iconSize: [14, 14], iconAnchor: [7, 7],
    html: `<div style="transform:rotate(${deg}deg);color:${color}">▲</div>` })

/** 번호 표시: 싣는 곳 = 흰 동그라미, 내리는 곳 = 트럭 색 네모. 같은 번호끼리 한 작업(짝). 3개 넘으면 "2·3·5+2" */
const stopLabel = (seqs: number[]) => seqs.slice(0, 3).join('·') + (seqs.length > 3 ? `+${seqs.length - 3}` : '')
const iconCache = new Map<string, L.DivIcon>()   // 같은 모양이면 같은 아이콘 → 다시 그릴 때 표시가 바뀌지 않아 클릭이 끊기지 않음
const stopIcon = (kind: 'pick' | 'drop', color: string, seqs: number[]) => {
  const label = stopLabel(seqs)
  const key = `${kind}|${color}|${label}`
  let icon = iconCache.get(key)
  if (!icon) {
    icon = L.divIcon({ className: 'route-stop', iconSize: [0, 0],
      html: kind === 'pick'
        ? `<div class="pick" style="border-color:${color};color:${color}">${label}</div>`
        : `<div class="drop" style="background:${color}">${label}</div>` })
    iconCache.set(key, icon)
  }
  return icon
}

/** 트럭·대여소·역할(싣기/내리기)별로 작업을 묶는다 (한 곳에서 여러 번이면 번호를 합쳐 하나만 그리게) */
function groupStops(tasks: Task[]) {
  const g = new Map<string, { kind: 'pick' | 'drop'; truck: number; st: Task['src']; jobs: Task[] }>()
  for (const t of tasks) {
    for (const [kind, st] of [['pick', t.src], ['drop', t.dst]] as const) {
      const k = `${kind}-${t.truck}-${st.id}`
      if (!g.has(k)) g.set(k, { kind, truck: t.truck, st, jobs: [] })
      g.get(k)!.jobs.push(t)
    }
  }
  return [...g.entries()]
}

const pinIcon = L.divIcon({ className: 'sel-pin', iconSize: [44, 44], iconAnchor: [22, 22],
  html: '<div class="ring"></div><div class="dot"></div>' })

/** 고른 대여소: 깜빡이는 원 + 항상 보이는 이름표 (경로 화면에서는 그곳에서 할 일도) */
function SelectedPin({ station, tasks }: { station: Station; tasks?: Task[] }) {
  const jobs = (tasks ?? []).flatMap((t) => [
    ...(t.src.id === station.id ? [`트럭 ${t.truck}호 ${t.seq}번째 · ${t.bikes}대 싣기`] : []),
    ...(t.dst.id === station.id ? [`트럭 ${t.truck}호 ${t.seq}번째 · ${t.bikes}대 내리기`] : []),
  ])
  return (
    <Marker key={station.id} position={[station.lat, station.lon]} icon={pinIcon} zIndexOffset={2000} interactive={false}>
      <Tooltip permanent direction="top" offset={[0, -18]} className="sel-label">
        <b>{station.name}</b>
        {jobs.map((j) => <div key={j}>{j}</div>)}
      </Tooltip>
    </Marker>
  )
}

function riskOf(net: number, threshold: number): Risk {
  return net >= threshold ? 'shortage' : net <= -threshold ? 'surplus' : 'normal'
}

function MapClick({ onClick }: { onClick: () => void }) {
  useMapEvents({ click: onClick })
  return null
}

function FlyTo({ station }: { station?: Station }) {
  const map = useMap()
  useEffect(() => {
    if (station) map.flyTo([station.lat, station.lon], Math.max(map.getZoom(), 14), { duration: 0.6 })
  }, [station, map])
  return null
}

export function StationMap({ stations, items, showActual, threshold, selected, onSelect, tasks, onClear }: Props) {
  const planMode = !!tasks
  const selectedStation = stations.find((s) => s.id === selected)
  // 고른 대여소에 들르는 트럭 (경로 화면): 그 트럭만 진하게, 나머지는 흐리게
  const focus = new Set((tasks ?? []).filter((t) => t.src.id === selected || t.dst.id === selected).map((t) => t.truck))
  const orderedTasks = tasks && [...tasks].sort((a, b) => Number(focus.has(a.truck)) - Number(focus.has(b.truck)))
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
      <FlyTo station={selectedStation} />
      {onClear && <MapClick onClick={onClear} />}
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
          bubblingMouseEvents={false}   // 원을 누른 것이 지도 빈 곳 누르기로 번지지 않게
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
      {orderedTasks?.map((t) => {
        const color = TRUCK_COLORS[(t.truck - 1) % TRUCK_COLORS.length]
        const dim = focus.size > 0 && !focus.has(t.truck)   // 고른 대여소에 들르지 않는 트럭은 흐리게
        const f = focus.has(t.truck) ? 'f' : dim ? 'd' : 'n'  // key 에 넣어 강조한 트럭을 맨 위에 다시 그리게
        const go: LatLon[] = t.path ?? [[t.src.lat, t.src.lon], [t.dst.lat, t.dst.lon]]
        const arrow = midArrow(go)
        const dist = t.road_km != null ? ` · 도로 ${t.road_km.toFixed(1)}km` : ''
        const time = t.road_min != null ? ` · 약 ${Math.max(1, Math.round(t.road_min))}분` : ''
        return [
          // 빈 차 이동: 흰 테두리 위에 트럭 색 점선 (지도 도로 색에 묻히지 않게)
          t.approach && (
            <Polyline key={`ab-${f}-${t.truck}-${t.seq}`} positions={t.approach} interactive={false}
              pathOptions={{ color: '#fff', weight: 6, opacity: dim ? 0.2 : 0.9 }} />
          ),
          t.approach && (
            <Polyline key={`a-${f}-${t.truck}-${t.seq}`} positions={t.approach}
              pathOptions={{ color, weight: 3.5, opacity: dim ? 0.15 : 0.95, dashArray: '8 7', lineCap: 'butt' }}>
              <Tooltip sticky>트럭 {t.truck}호: 빈 차로 {t.src.name}(으)로 이동{t.approach_km != null ? ` · ${t.approach_km.toFixed(1)}km` : ''}</Tooltip>
            </Polyline>
          ),
          <Polyline key={`g-${f}-${t.truck}-${t.seq}`} positions={go}
            pathOptions={{ color, weight: (3 + Math.min(t.bikes, 10) * 0.3) * (f === 'f' ? 1.3 : 1), opacity: dim ? 0.15 : 0.9,
              dashArray: t.path ? undefined : '6 4' }}>
            <Tooltip sticky>
              트럭 {t.truck}호 {t.seq}번째: {t.src.name} → {t.dst.name} <b>{t.bikes}대</b>{dist}{time}
            </Tooltip>
          </Polyline>,
          arrow && <Marker key={`r-${t.truck}-${t.seq}`} position={arrow.at} icon={arrowIcon(color, arrow.deg)} interactive={false}
            opacity={dim ? 0.2 : 1} zIndexOffset={f === 'f' ? 1000 : 0} />,
        ]
      })}
      {tasks && groupStops(tasks).map(([k, { kind, truck, st, jobs }]) => {
        const color = TRUCK_COLORS[(truck - 1) % TRUCK_COLORS.length]
        const verb = kind === 'pick' ? '싣기' : '내리기'
        const dim = focus.size > 0 && !focus.has(truck)
        return (
          <Marker key={k} position={[st.lat, st.lon]} icon={stopIcon(kind, color, jobs.map((t) => t.seq))}
            opacity={dim ? 0.25 : 1}
            zIndexOffset={(kind === 'pick' ? 200 : 100) + (focus.has(truck) ? 1000 : 0)} eventHandlers={{ click: () => onSelect(st.id) }}>
            <Tooltip>
              <b>{st.name}</b> · 트럭 {truck}호 {kind === 'pick' ? '싣는 곳' : '내리는 곳'}
              {jobs.map((t) => (
                <div key={t.seq}>{t.seq}번: {t.bikes}대 {verb} {kind === 'pick' ? `→ ${t.dst.name}` : `← ${t.src.name}`}</div>
              ))}
            </Tooltip>
          </Marker>
        )
      })}
      {selectedStation && <SelectedPin station={selectedStation} tasks={tasks} />}
    </MapContainer>
  )
}
