import type { PlanParams, PlanSource, Rebalance, StockMode } from '../api/types'

export const TRUCK_COLORS = ['#7048e8', '#0ca678', '#f08c00', '#e64980', '#1098ad', '#5c940d', '#d6336c', '#495057', '#3b5bdb', '#c2255c']

const SOURCE_LABEL: Record<PlanSource, string> = {
  ai_safe: 'AI (넉넉하게)',
  ai: 'AI (평균)',
  ai_hourly: 'AI 1시간 모델',
  base: '평균 방식',
  actual: '실제값(상한)',
}
const SOURCE_ORDER: PlanSource[] = ['ai_safe', 'ai', 'base', 'actual']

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

export function PlanPanel({ live = false, liveStock = false, plan, loading, params, source, onParams, onSource, onSelect }: Props) {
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

  return (
    <div className="plan">
      <div className="panel">
        <h3>작업 조건</h3>
        <div className="fields">
          <NumField label="트럭" value={params.trucks} min={1} max={10} unit="대" onChange={set('trucks')} />
          <NumField label="적재량" value={params.capacity} min={1} max={60} unit="대/트럭" onChange={set('capacity')} />
          <NumField label="왕복" value={params.rounds} min={1} max={5} unit="회" onChange={set('rounds')} />
          {stock !== 'live' && (
            <NumField label="평균 재고" value={params.base_stock} min={0} max={50} unit="대/대여소" onChange={set('base_stock')} />
          )}
        </div>
        <div className="seg">
          {canLive && <button className={stock === 'live' ? 'on' : ''} onClick={() => setStock('live')}>재고: 타슈 실시간</button>}
          <button className={stock === 'estimated' ? 'on' : ''} onClick={() => setStock('estimated')}>재고: 과거 기록으로 추정</button>
          <button className={stock === 'uniform' ? 'on' : ''} onClick={() => setStock('uniform')}>재고: 모두 같게</button>
        </div>
        <div className="seg">
          {sources.map((s) => (
            <button key={s} className={s === source ? 'on' : ''} onClick={() => onSource(s)}>{SOURCE_LABEL[s]}</button>
          ))}
        </div>
        <p className="hint">
          {canLive && <>"타슈 실시간"은 타슈 Open API로 받은 지금 자전거 수이며, 거치대가 꽉 차지 않도록 빈 거치대만큼만 채웁니다.
          내일 시간대를 고르면 지금부터 그때까지의 흐름은 반영되지 않습니다. </>}
          "과거 기록으로 추정"은 대여소마다 보통 필요했던 대수를 보고 전체 자전거(평균 재고 × 대여소 수)를 나눠 줍니다
          (실제 확인한 평균은 대여소당 약 2대). "모두 같게"는 모든 대여소에 평균 재고만큼 둡니다.
          "넉넉하게"는 70% 확률로 충분한 양(분위수 예측)으로 계획합니다. 덜 채우는 손해가 더 크기 때문입니다.
        </p>
      </div>

      {loading && <div className="panel">계산 중…</div>}
      {plan && !loading && (
        <>
          <div className="cards">
            <div className="card">
              <div className="label">옮길 자전거</div>
              <div className="value">{plan.moved}대<small> / 필요 {plan.total_need}</small></div>
            </div>
            <div className="card">
              <div className="label">트럭 이동 거리</div>
              <div className="value">{plan.route_km.reduce((a, b) => a + b, 0).toFixed(1)}km</div>
            </div>
            {plan.effect.none && <div className="card wide">
              <div className="label">놓친 대여 (자전거가 없어 못 빌린 건수, 이날 실제 기록으로 시뮬레이션)</div>
              <div className="value">
                {none.toLocaleString()} → <span className="good">{after.toLocaleString()}</span>
                <small> ({savedPct > 0 ? '−' : ''}{savedPct.toFixed(1)}%)</small>
              </div>
            </div>}
          </div>

          <div className="panel">
            <h3>작업 지시서</h3>
            {plan.tasks.length === 0 && <p className="hint">옮길 작업이 없습니다.</p>}
            {[...byTruck.entries()].map(([truck, tasks]) => (
              <div key={truck} className="truck">
                <div className="truck-head" style={{ color: TRUCK_COLORS[(truck - 1) % TRUCK_COLORS.length] }}>
                  ● 트럭 {truck}호 · {tasks.reduce((a, t) => a + t.bikes, 0)}대 · {plan.route_km[truck - 1]?.toFixed(1)}km
                </div>
                <ol>
                  {tasks.map((t) => (
                    <li key={`${t.seq}`}>
                      <button className="link" onClick={() => onSelect(t.src.id)}>{t.src.name}</button>
                      <span className="arrow"> → </span>
                      <button className="link" onClick={() => onSelect(t.dst.id)}>{t.dst.name}</button>
                      <b className="bikes">{t.bikes}대</b>
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
