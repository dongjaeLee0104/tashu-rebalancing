import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { TruckAdvice } from '../api/types'

interface Props {
  advice: TruckAdvice | null
  loading: boolean
  current: number                      // 지금 계획에 쓰는 트럭 수
  onPick: (trucks: number) => void
}

const REC = '#7048e8'
const CUR = '#b197fc'
const OTHER = '#dee2e6'

/** 트럭 수별로 옮길 수 있는 자전거 — 더 늘려도 별로 늘지 않는 지점이 추천 */
export function TruckChart({ advice, loading, current, onPick }: Props) {
  if (!advice) return <div className="panel"><h3>트럭 몇 대가 필요할까?</h3><p className="hint">{loading ? '계산 중…' : '-'}</p></div>
  const rows = advice.options.map((o) => ({ ...o, name: `${o.trucks}대` }))
  const last = advice.options[advice.options.length - 1]
  const atMax = advice.recommended === last.trucks && last.gain >= advice.per_truck / 2
  const replay = last.saved_rentals !== null

  return (
    <div className="panel truck-chart">
      <div className="panel-head">
        <h3>트럭 몇 대가 필요할까?</h3>
        {current !== advice.recommended && (
          <button className="pill" onClick={() => onPick(advice.recommended)}>추천대로 {advice.recommended}대로 보기</button>
        )}
      </div>
      <p className="lead">
        추천 <b style={{ color: REC }}>{advice.recommended}대</b>
        {atMax
          ? ` — ${last.trucks}대까지 늘려도 계속 더 옮길 수 있어요. 트럭이 많을수록 좋은 날입니다.`
          : ' — 이보다 늘려도 더 옮길 자전거가 거의 없어요.'}
      </p>
      <div style={{ height: 150 }}>
        <ResponsiveContainer>
          <BarChart data={rows} margin={{ top: 18, right: 4, left: -18, bottom: 0 }}>
            <XAxis dataKey="name" tickLine={false} axisLine={false} fontSize={12} />
            <YAxis tickLine={false} axisLine={false} fontSize={11} />
            <Tooltip cursor={{ fill: '#f8f9fa' }} formatter={(v) => [`${v}대`, '옮기는 자전거']}
              labelFormatter={(l, p) => {
                const o = p?.[0]?.payload
                return o ? `트럭 ${l} · ${o.route_km.toFixed(0)}km${o.saved_rentals !== null ? ` · 실제로 ${o.saved_rentals}건 살림` : ''}` : l
              }} />
            <Bar dataKey="moved" radius={[4, 4, 0, 0]} cursor="pointer" onClick={(d) => onPick((d as unknown as { trucks: number }).trucks)}>
              {rows.map((r) => (
                <Cell key={r.trucks} fill={r.trucks === advice.recommended ? REC : r.trucks === current ? CUR : OTHER} />
              ))}
              <LabelList dataKey={replay ? 'saved_rentals' : 'moved'} position="top" fontSize={11}
                formatter={(v) => (replay ? `+${v}건` : `${v}`)} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="hint">
        막대 = 트럭 수별로 옮기는 자전거 수{replay ? ', 위 숫자 = 이날 실제 기록으로 계산한 "살린 대여"' : ''}.
        트럭 1대를 더 보내도 그 트럭 짐칸의 절반({advice.per_truck / 2}대)도 못 채우면 그만 늘립니다. 막대를 누르면 그 트럭 수로 경로를 봅니다.
      </p>
    </div>
  )
}
