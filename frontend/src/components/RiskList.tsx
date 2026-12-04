import type { ForecastItem, Station } from '../api/types'
import { RISK_COLOR } from './StationMap'

interface Props {
  items: ForecastItem[]
  stations: Map<string, Station>
  selected: string | null
  onSelect: (id: string) => void
  stockTitle?: string   // 재고 숫자 설명 (실시간: 지금 타슈 재고 / 그 외: 추정)
}

function Section({ title, color, rows, stations, selected, onSelect, stockTitle }: {
  title: string
  color: string
  rows: ForecastItem[]
  stations: Map<string, Station>
  selected: string | null
  onSelect: (id: string) => void
  stockTitle?: string
}) {
  return (
    <div className="risk-section">
      <h3 style={{ color }}>
        {title} <span className="count">{rows.length}곳</span>
      </h3>
      <ol>
        {rows.slice(0, 10).map((r) => (
          <li key={r.id} className={r.id === selected ? 'active' : ''} onClick={() => onSelect(r.id)}>
            <span className="name">{stations.get(r.id)?.name ?? r.id}</span>
            <span className="net" style={{ color }}>
              {r.pred_net > 0 ? '+' : ''}
              {r.pred_net.toFixed(1)}
            </span>
            {r.stock !== null && <span className="actual" title={stockTitle}>재고 {r.stock}</span>}
            {r.actual_net !== null && (
              <span className="actual" title="실제 순유출">
                실제 {r.actual_net > 0 ? '+' : ''}
                {r.actual_net}
              </span>
            )}
          </li>
        ))}
      </ol>
    </div>
  )
}

export function RiskList({ items, stations, selected, onSelect, stockTitle = '시간대 시작 때 추정 재고' }: Props) {
  const shortage = items.filter((i) => i.risk === 'shortage').sort((a, b) => b.pred_net - a.pred_net)
  const surplus = items.filter((i) => i.risk === 'surplus').sort((a, b) => a.pred_net - b.pred_net)
  return (
    <div className="risk-list">
      <Section title="자전거 부족 위험" color={RISK_COLOR.shortage} rows={shortage}
        stations={stations} selected={selected} onSelect={onSelect} stockTitle={stockTitle} />
      <Section title="자전거 과잉 위험" color={RISK_COLOR.surplus} rows={surplus}
        stations={stations} selected={selected} onSelect={onSelect} stockTitle={stockTitle} />
    </div>
  )
}
