import { useEffect, useRef } from 'react'
import type { PlanParams, PlanSource, Rebalance, StockMode } from '../api/types'

export const TRUCK_COLORS = ['#7048e8', '#0ca678', '#f08c00', '#e64980', '#1098ad', '#5c940d', '#d6336c', '#495057', '#3b5bdb', '#c2255c']

export const SOURCE_LABEL: Record<PlanSource, string> = {
  ai_safe: 'AI 추천 (넉넉하게)',
  ai: 'AI (딱 맞게)',
  ai_hourly: 'AI 첫 버전',
  base: '평소 평균대로',
  actual: '정답을 알았다면',
}
const SOURCE_HELP: Record<PlanSource, string> = {
  ai_safe: '모자랄 수 있는 양을 조금 넉넉하게 잡아 채웁니다. 덜 채워서 생기는 손해가 더 커서 기본으로 씁니다.',
  ai: 'AI가 예측한 양만큼 딱 맞게 채웁니다.',
  ai_hourly: '1시간 단위 예측을 더한 첫 버전입니다.',
  base: '요일·시간대별 평소 평균만 보고 채웁니다 (비교용).',
  actual: '그날 실제로 일어난 일을 미리 안다고 가정한 계획입니다. 도달할 수 있는 최대치(비교용).',
}
const SOURCE_ORDER: PlanSource[] = ['ai_safe', 'ai', 'base', 'actual']
const STOCK_LABEL: Record<StockMode, string> = { live: '타슈 실시간', estimated: '과거 기록으로 추정', uniform: '모두 같게' }

interface Props {
  live?: boolean
  liveStock?: boolean   // 타슈 실시간 재고를 쓸 수 있음
  plan: Rebalance | null
  loading: boolean
  params: PlanParams
  source: PlanSource
  onParams: (p: PlanParams) => void
  onSource: (s: PlanSource) => void
  onSelect: (id: string) => void
  selected?: string | null       // 지도에서 고른 대여소
  recommended?: number | null   // 추천 트럭 수
  truckManual?: boolean         // 사용자가 트럭 수를 직접 골랐나
  onAutoTrucks?: () => void     // 다시 추천 수로
}

function NumField({ label, value, min, max, onChange, unit }: {
  label: string; value: number; min: number; max: number; unit: string; onChange: (v: number) => void
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <input type="number" value={value} min={min} max={max}
        onChange={(e) => onChange(Math.min(max, Math.max(min, Number(e.target.value) || min)))} />
      <small>{unit}</small>
    </label>
  )
}

/** 추천 경로를 엑셀에서 열 수 있는 CSV로 (운영팀 시스템에 넣어 쓰는 용도) */
function downloadCsv(plan: Rebalance) {
  const head = ['트럭', '순서', '싣는 곳', '싣는 곳 ID', '내리는 곳', '내리는 곳 ID', '자전거(대)', '거리(km)']
  const rows = plan.tasks.map((t) => [t.truck, t.seq, t.src.name, t.src.id, t.dst.name, t.dst.id, t.bikes, t.road_km ?? t.km])
  const esc = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`
  const csv = '﻿' + [head, ...rows].map((r) => r.map(esc).join(',')).join('\r\n')   // BOM: 엑셀에서 한글이 깨지지 않게
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  a.download = `타슈_추천경로_${plan.date}_${plan.window}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}

/** 그 줄이 화면에 다 보이지 않을 때만 가운데로 스크롤 (이미 보이면 그대로) */
export function revealRow(el: Element | null | undefined) {
  if (!el) return
  const r = el.getBoundingClientRect()
  let top = 0, bottom = window.innerHeight
  for (let p = el.parentElement; p; p = p.parentElement) {
    if (p.scrollHeight > p.clientHeight && getComputedStyle(p).overflowY !== 'visible') {
      const b = p.getBoundingClientRect()
      top = Math.max(top, b.top); bottom = Math.min(bottom, b.bottom)
      break
    }
  }
  if (r.top < top || r.bottom > bottom) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

const fmtMin = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}시간 ${Math.round(m % 60)}분` : `${Math.round(m)}분`)

export function PlanPanel({ live = false, liveStock = false, plan, loading, params, source, onParams, onSource, onSelect,
  recommended = null, truckManual = false, onAutoTrucks, selected = null }: Props) {
  const set = (k: 'base_stock' | 'trucks' | 'capacity' | 'rounds') => (v: number) => onParams({ ...params, [k]: v })
  const setStock = (stock: StockMode) => onParams({ ...params, stock })
  const canLive = live && liveStock
  const stock: StockMode = params.stock === 'live' && !canLive ? 'estimated' : params.stock
  const byTruck = new Map<number, Rebalance['tasks']>()
  plan?.tasks.forEach((t) => byTruck.set(t.truck, [...(byTruck.get(t.truck) ?? []), t]))
  const none = plan?.effect.none?.lost_rentals ?? 0
  const after = plan?.effect.plan?.lost_rentals ?? 0
  const sources = live ? SOURCE_ORDER.filter((s) => s === 'ai_safe' || s === 'ai') : SOURCE_ORDER
  const savedPct = none ? ((none - after) / none) * 100 : 0
  const totalKm = plan?.route_km.reduce((a, b) => a + b, 0) ?? 0
  const road = plan?.routing === 'road'
  const listRef = useRef<HTMLDivElement>(null)
  // 고른 대여소에 들르는 트럭: 목록에서도 나머지 트럭은 흐리게
  const focusTrucks = new Set(plan?.tasks.filter((t) => t.src.id === selected || t.dst.id === selected).map((t) => t.truck) ?? [])
  // 지도에서 고르면 목록의 그 작업이 보이게 (이미 다 보이면 움직이지 않음)
  useEffect(() => {
    if (selected) revealRow(listRef.current?.querySelector('li.on'))
  }, [selected])

  return (
    <div className="plan">
      {loading && <div className="panel">경로 계산 중…</div>}
      {plan && !loading && (
        <>
          <div className="cards">
            <div className="card">
              <div className="label">옮길 자전거</div>
              <div className="value">{plan.moved}대<small> / 모자란 양 {plan.total_need}대</small></div>
            </div>
            <div className="card">
              <div className="label">트럭 이동 거리 (합계)</div>
              <div className="value">{totalKm.toFixed(0)}km<small> {road ? '도로 기준' : '직선 기준'}</small></div>
            </div>
            {plan.effect.none && <div className="card wide">
              <div className="label">자전거가 없어 못 빌린 건수 (이날 실제 기록으로 계산)</div>
              <div className="value">
                {none.toLocaleString()}건 → <span className="good">{after.toLocaleString()}건</span>
                <small> ({savedPct > 0 ? '−' : ''}{savedPct.toFixed(1)}%)</small>
              </div>
            </div>}
          </div>

          <div className="panel">
            <div className="panel-head">
              <h3>트럭별 추천 경로</h3>
              {plan.tasks.length > 0 && <button className="pill" onClick={() => downloadCsv(plan)}>엑셀(CSV)로 내보내기</button>}
            </div>
            <p className="truck-basis">
              {!truckManual && recommended != null && <>추천 트럭 수 <b>{plan.params.trucks}대</b>로 계획했어요.</>}
              {(truckManual || recommended == null) && <>직접 고른 <b>{plan.params.trucks}대</b>로 계획했어요.</>}
              {truckManual && recommended != null && recommended !== plan.params.trucks && (
                <> (추천 {recommended}대) <button className="pill" onClick={onAutoTrucks}>추천대로 보기</button></>
              )}
            </p>
            <p className="hint" style={{ marginTop: 4 }}>
              지도에서 흰 동그라미 번호는 싣는 곳, 색 네모 번호는 내리는 곳이고 같은 번호끼리 짝입니다 (한 곳에서 여러 번이면 "2·3·5"처럼 합쳐 보여요). 같은 곳에 내리거나 같은 곳에서 싣는 작업은 한 트럭이 한 번에 처리해요 (두 곳에서 싣고 한 번에 내리기, 한 번 싣고 여러 곳에 내리기). 지도의 실선은 싣고 가는 길, 점선은 빈 차로 다음 싣는 곳에 가는 길입니다 (트럭 이동 거리에 포함).
              이름을 누르면 지도에서 보여줍니다.
              {plan.stock_basis ? ` 재고 기준: ${plan.stock_basis}.` : ''}
              {road ? ' 경로는 OpenStreetMap 도로 기준 예상이며 실시간 교통은 반영하지 않습니다.' : ' 길찾기를 쓸 수 없어 직선으로 표시했습니다.'}
            </p>
            {plan.tasks.length === 0 && <p className="hint">옮길 곳이 없습니다.</p>}
            <div ref={listRef}>
            {[...byTruck.entries()].map(([truck, tasks]) => (
              <div key={truck} className={`truck${focusTrucks.size && !focusTrucks.has(truck) ? ' dim' : ''}`}>
                <div className="truck-head" style={{ color: TRUCK_COLORS[(truck - 1) % TRUCK_COLORS.length] }}>
                  ● 트럭 {truck}호 · {tasks.reduce((a, t) => a + t.bikes, 0)}대 · {plan.route_km[truck - 1]?.toFixed(1)}km
                  {plan.route_min?.[truck - 1] != null && ` · 운전 약 ${fmtMin(plan.route_min[truck - 1])}`}
                </div>
                <ol>
                  {tasks.map((t) => (
                    <li key={`${t.seq}`} className={selected && (t.src.id === selected || t.dst.id === selected) ? 'on' : undefined}>
                      <button className={`link${selected === t.src.id ? ' on' : ''}`} onClick={() => onSelect(t.src.id)}>{t.src.name}</button>
                      <span className="arrow"> → </span>
                      <button className={`link${selected === t.dst.id ? ' on' : ''}`} onClick={() => onSelect(t.dst.id)}>{t.dst.name}</button>
                      <b className="bikes">{t.bikes}대</b>
                      {t.road_km != null && <small className="leg"> {t.road_km.toFixed(1)}km</small>}
                    </li>
                  ))}
                </ol>
              </div>
            ))}
            </div>
          </div>
        </>
      )}

      <details className="panel conditions">
        <summary>
          <b>조건 바꾸기</b>
          <span className="hint"> 트럭 {params.trucks}대 · 1대에 {params.capacity}대씩 {params.rounds}번 · 재고 {STOCK_LABEL[stock]} · {SOURCE_LABEL[source]}</span>
        </summary>
        <div className="fields">
          <NumField label="트럭 수" value={params.trucks} min={1} max={10} unit="대" onChange={set('trucks')} />
          <NumField label="한 번에" value={params.capacity} min={1} max={60} unit="대 싣기" onChange={set('capacity')} />
          <NumField label="왕복" value={params.rounds} min={1} max={5} unit="번" onChange={set('rounds')} />
          {stock !== 'live' && (
            <NumField label="평균 재고" value={params.base_stock} min={0} max={50} unit="대/곳" onChange={set('base_stock')} />
          )}
        </div>
        <div className="seg-label">지금 자전거 수</div>
        <div className="seg">
          {(['live', 'estimated', 'uniform'] as StockMode[]).filter((m) => m !== 'live' || canLive).map((m) => (
            <button key={m} className={stock === m ? 'on' : ''} onClick={() => setStock(m)}>{STOCK_LABEL[m]}</button>
          ))}
        </div>
        <div className="seg-label">계획 방식</div>
        <div className="seg">
          {sources.map((s) => (
            <button key={s} className={s === source ? 'on' : ''} title={SOURCE_HELP[s]} onClick={() => onSource(s)}>{SOURCE_LABEL[s]}</button>
          ))}
        </div>
        <p className="hint">
          {SOURCE_HELP[source]}{' '}
          {stock === 'live' && '"타슈 실시간"은 지금 자전거 수에 그 시간대가 시작될 때까지 빠져나가고 들어올 예측을 더한 값이며, 빈 거치대보다 많이 채우지 않습니다. '}
          {stock === 'estimated' && '"과거 기록으로 추정"은 대여소마다 평소 필요했던 대수를 보고 전체 자전거(평균 재고 × 대여소 수)를 나눠 줍니다. 실제로 확인한 평균은 대여소당 약 2대입니다. '}
          {stock === 'uniform' && '"모두 같게"는 모든 대여소에 평균 재고만큼 있다고 가정합니다. '}
        </p>
      </details>
    </div>
  )
}
