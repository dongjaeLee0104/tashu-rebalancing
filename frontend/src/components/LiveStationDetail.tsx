import { useEffect, useRef, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import type { LiveStation, LiveWindow } from '../api/types'

const WIN_LABEL: Record<LiveWindow, string> = { am: '출근', day: '낮', pm: '퇴근' }

interface Props {
  id: string
  date: string
  window: LiveWindow
  onClose: () => void
}

// 실시간 모드: 예보가 있는 날짜·시간대별 예측 대여·반납 (아직 일어나지 않은 일이라 실제값 없음)
export function LiveStationDetail({ id, date, window, onClose }: Props) {
  const [data, setData] = useState<LiveStation | null>(null)
  const [error, setError] = useState<string | null>(null)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    ref.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [id])

  useEffect(() => {
    let alive = true
    setError(null)
    api.liveStation(id).then((d) => alive && setData(d)).catch((e) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [id])

  const rows = data?.slots.map((s) => ({
    ...s,
    label: `${Number(s.date.slice(5, 7))}/${Number(s.date.slice(8))} ${WIN_LABEL[s.window]}`,
    current: s.date === date && s.window === window,
  })) ?? []
  const cur = rows.find((r) => r.current)

  return (
    <div className="detail" ref={ref}>
      <div className="detail-head">
        <h3>{data?.name ?? id}</h3>
        <button onClick={onClose} aria-label="닫기">✕</button>
      </div>
      {error && <p className="error">{error}</p>}
      {cur && (
        <p className="hint">
          선택한 시간대 예측: 대여 {cur.pred_rentals.toFixed(1)} · 반납 {cur.pred_returns.toFixed(1)} →
          {' '}<b>{cur.pred_net > 0 ? `${cur.pred_net.toFixed(1)}대 빠져나감` : `${(-cur.pred_net).toFixed(1)}대 쌓임`}</b>
          {cur.pred_net_q70 > cur.pred_net && <> (넉넉하게 보면 {cur.pred_net_q70.toFixed(1)}대)</>}
        </p>
      )}
      {data && (
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={rows} margin={{ left: -20, right: 8 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="label" fontSize={10} interval={0} angle={-30} textAnchor="end" height={45} />
            <YAxis fontSize={11} />
            <Tooltip formatter={(v) => Number(v).toFixed(1)} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Bar dataKey="pred_rentals" name="예측 대여" fill="#e03131">
              {rows.map((r) => <Cell key={r.label} fillOpacity={r.current ? 1 : 0.45} />)}
            </Bar>
            <Bar dataKey="pred_returns" name="예측 반납" fill="#1971c2">
              {rows.map((r) => <Cell key={r.label} fillOpacity={r.current ? 1 : 0.45} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
