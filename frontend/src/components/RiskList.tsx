import { useEffect, useRef } from 'react'
import type { ForecastItem, Station } from '../api/types'
import { revealRow } from './PlanPanel'
import { RISK_COLOR } from './StationMap'

interface Props {
  items: ForecastItem[]
  stations: Map<string, Station>
  selected: string | null
  onSelect: (id: string) => void
  stockTitle?: string   // 재고 숫자 설명 (실시간: 지금 타슈 재고 / 그 외: 추정)
  stockBasis?: boolean  // 실제 재고까지 보고 판단했는지 (shortfall 사용)
}

function Section({ title, help, color, rows, value, stations, selected, onSelect, stockTitle }: {
  title: string
  help: string
  color: string
  rows: ForecastItem[]
  value: (r: ForecastItem) => number
  stations: Map<string, Station>
  selected: string | null
  onSelect: (id: string) => void
  stockTitle?: string
}) {
  const ref = useRef<HTMLDivElement>(null)
  // 지도에서 고르면 목록의 그 대여소가 보이게 (이미 보이면 움직이지 않음)
  useEffect(() => {
    if (selected) revealRow(ref.current?.querySelector('li.active'))
  }, [selected])
  return (
    <div className="risk-section" ref={ref}>
      <h3 style={{ color }}>
        {title} <span className="count">{rows.length}곳</span>
      </h3>
      <p className="hint" style={{ margin: '0 0 6px' }}>{help}</p>
      {rows.length === 0 && <p className="hint">없습니다.</p>}
      <ol>
        {rows.slice(0, 10).map((r) => (
          <li key={r.id} className={r.id === selected ? 'active' : ''} onClick={() => onSelect(r.id)}>
            <span className="name">{stations.get(r.id)?.name ?? r.id}</span>
            <span className="net" style={{ color }}>{Math.round(Math.abs(value(r)))}대</span>
            {r.stock !== null && <span className="actual" title={stockTitle}>재고 {r.stock}</span>}
            {r.actual_net !== null && (
              <span className="actual" title="그날 실제로 빠져나간(+) 또는 쌓인(−) 자전거">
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

export function RiskList({ items, stations, selected, onSelect, stockTitle = '시간대 시작 때 추정 재고', stockBasis = false }: Props) {
  const value = (r: ForecastItem) => (stockBasis && r.shortfall != null ? r.shortfall : r.pred_net)
  const shortage = items.filter((i) => i.risk === 'shortage').sort((a, b) => value(b) - value(a))
  const surplus = items.filter((i) => i.risk === 'surplus').sort((a, b) => value(a) - value(b))
  return (
    <div className="risk-list">
      <Section title="자전거가 모자랄 곳" color={RISK_COLOR.shortage} rows={shortage} value={value}
        help={stockBasis
          ? '지금 재고와 들어올 반납을 써도 빌리려는 사람에게 이만큼 모자랄 것으로 예측돼요.'
          : '이 시간대에 빌려가는 수가 반납보다 이만큼 많을 것으로 예측돼요.'}
        stations={stations} selected={selected} onSelect={onSelect} stockTitle={stockTitle} />
      <Section title="자전거가 남을 곳" color={RISK_COLOR.surplus} rows={surplus} value={value}
        help={stockBasis
          ? '이 시간대에 쓰고도 이만큼 남을 곳이에요. 여기서 가져다 모자랄 곳에 채웁니다.'
          : '반납이 더 많아 자전거가 쌓일 곳이에요. 여기서 가져다 모자랄 곳에 채웁니다.'}
        stations={stations} selected={selected} onSelect={onSelect} stockTitle={stockTitle} />
    </div>
  )
}
