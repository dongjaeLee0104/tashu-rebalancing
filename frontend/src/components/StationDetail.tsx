import { useEffect, useRef, useState } from 'react'
import { CartesianGrid, Legend, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import type { ForecastItem, StationHourly } from '../api/types'

interface Props {
  id: string
  date: string
  windowRange: [number, number]
  item?: ForecastItem
  onClose: () => void
  autoScroll?: boolean   // 고르면 카드로 스크롤 (경로 화면에서는 목록 자리를 지키려고 끔)
}

export function StationDetail({ id, date, windowRange, item, onClose, autoScroll = true }: Props) {
  const [data, setData] = useState<StationHourly | null>(null)
  const [error, setError] = useState<string | null>(null)
  const ref = useRef<HTMLDivElement>(null)

  // 대여소를 고르면 그래프가 보이도록 스크롤
  useEffect(() => {
    if (autoScroll) ref.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [id, autoScroll])

  useEffect(() => {
    let alive = true
    setError(null)
    api.stationHourly(id, date).then((d) => alive && setData(d)).catch((e) => alive && setError(e.message))
    return () => {
      alive = false
    }
  }, [id, date])

  return (
    <div className="detail" ref={ref}>
      <div className="detail-head">
        <h3>{data?.name ?? '불러오는 중…'}</h3>
        <button onClick={onClose} aria-label="닫기">✕</button>
      </div>
      {error && <p className="error">대여소 정보를 불러오지 못했어요. ({error})</p>}
      {item && (
        <div className="mini-stats">
          <div><span>시작 때 재고</span><b>{item.stock !== null ? `${item.stock}대` : '-'}</b><small>과거 기록으로 추정</small></div>
          <div><span>예측</span><b>{item.pred_net >= 0 ? `${item.pred_net.toFixed(0)}대 빠짐` : `${(-item.pred_net).toFixed(0)}대 쌓임`}</b><small>빌려감 − 반납</small></div>
          <div><span>실제</span><b>{item.actual_net === null ? '-' : item.actual_net >= 0 ? `${item.actual_net}대 빠짐` : `${-item.actual_net}대 쌓임`}</b><small>그날 기록</small></div>
        </div>
      )}
      <p className="hint" style={{ margin: '0 0 4px' }}>노란 칸이 고른 시간대예요. 실선은 예측, 점선은 그날 실제 기록입니다.</p>
      {data && (
        <ResponsiveContainer width="100%" height={200}>
          <LineChart data={data.hours} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#eee" />
            <ReferenceArea x1={windowRange[0]} x2={Math.min(windowRange[1], 23)} fill="#fff3bf" fillOpacity={0.6} />
            <XAxis dataKey="hour" tickFormatter={(h) => `${h}시`} fontSize={11} />
            <YAxis allowDecimals={false} fontSize={11} />
            <Tooltip labelFormatter={(h) => `${h}시`} formatter={(v) => Number(v).toFixed(1)} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Line dataKey="pred_rentals" name="빌려감 예측" stroke="#d9480f" dot={false} strokeWidth={2} />
            <Line dataKey="actual_rentals" name="빌려감 실제" stroke="#d9480f" strokeDasharray="4 3" dot={false} />
            <Line dataKey="pred_returns" name="반납 예측" stroke="#1971c2" dot={false} strokeWidth={2} />
            <Line dataKey="actual_returns" name="반납 실제" stroke="#1971c2" strokeDasharray="4 3" dot={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  )
}
