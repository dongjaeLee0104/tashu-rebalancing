import { useEffect, useRef, useState } from 'react'
import { Bar, CartesianGrid, Cell, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import type { ForecastItem, LiveStation, LiveWindow } from '../api/types'
import { RISK_COLOR } from './StationMap'

const WIN_LABEL: Record<LiveWindow, string> = { am: '출근', day: '낮', pm: '퇴근' }

interface Props {
  id: string
  date: string
  window: LiveWindow
  item?: ForecastItem     // 고른 시간대의 이 대여소 예측 (재고·모자랄 대수 포함)
  onClose: () => void
  autoScroll?: boolean   // 고르면 카드로 스크롤 (경로 화면에서는 목록 자리를 지키려고 끔)
}

// 실시간 모드 대여소 카드: 지금 재고 · 거치대 · 시작 때 예상 재고 · 판단, 아래는 며칠치 예측
export function LiveStationDetail({ id, date, window, item, onClose, autoScroll = true }: Props) {
  const [data, setData] = useState<LiveStation | null>(null)
  const [error, setError] = useState<string | null>(null)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (autoScroll) ref.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [id, autoScroll])

  useEffect(() => {
    let alive = true
    setError(null)
    setData(null)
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
  const short = item?.shortfall
  const verdict = short == null ? null
    : item?.risk === 'shortage' ? { text: `${Math.round(short)}대 모자람`, color: RISK_COLOR.shortage }
    : item?.risk === 'surplus' ? { text: `${Math.round(-short)}대 여유`, color: RISK_COLOR.surplus }
    : { text: '괜찮음', color: '#495057' }

  return (
    <div className="detail" ref={ref}>
      <div className="detail-head">
        <h3>{data?.name ?? '불러오는 중…'}</h3>
        <button onClick={onClose} aria-label="닫기">✕</button>
      </div>
      {error && <p className="error">대여소 정보를 불러오지 못했어요. ({error})</p>}

      {data && (
        <div className="mini-stats">
          <div>
            <span>지금 재고</span>
            <b>{data.bikes_now !== null ? `${data.bikes_now}대` : '-'}</b>
            <small>{data.capacity !== null ? `거치대 ${data.capacity}개` : ''}{data.stock_time ? ` · ${data.stock_time}` : ''}</small>
          </div>
          <div>
            <span>{WIN_LABEL[window]} 시작 때</span>
            <b>{cur?.stock_start != null ? `${cur.stock_start}대` : item?.stock != null ? `${item.stock}대` : '-'}</b>
            <small>예상 재고</small>
          </div>
          <div>
            <span>판단</span>
            <b style={{ color: verdict?.color }}>{verdict?.text ?? '-'}</b>
            <small>재고·반납을 다 써도</small>
          </div>
        </div>
      )}

      {cur && (
        <p className="hint">
          {WIN_LABEL[window]} 시간대에 빌려갈 사람 약 {cur.pred_rentals.toFixed(0)}명, 반납 약 {cur.pred_returns.toFixed(0)}대로 예측돼요.
          {data?.capacity != null && data.bikes_now !== null && data.bikes_now > data.capacity && ' 거치대보다 자전거가 많이 세워져 있어, 가져오기 좋은 곳이에요.'}
        </p>
      )}
      {data && (
        <ResponsiveContainer width="100%" height={210}>
          <ComposedChart data={rows} margin={{ left: -20, right: 8 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="label" fontSize={10} interval={0} angle={-30} textAnchor="end" height={45} />
            <YAxis fontSize={11} allowDecimals={false} />
            <Tooltip formatter={(v, n) => [`${Number(v).toFixed(0)}대`, n]} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Bar dataKey="pred_rentals" name="빌려갈 수" fill="#e03131">
              {rows.map((r) => <Cell key={r.label} fillOpacity={r.current ? 1 : 0.45} />)}
            </Bar>
            <Bar dataKey="pred_returns" name="반납될 수" fill="#1971c2">
              {rows.map((r) => <Cell key={r.label} fillOpacity={r.current ? 1 : 0.45} />)}
            </Bar>
            {data.bikes_now !== null && (
              <Line dataKey="stock_start" name="시작 때 예상 재고" stroke="#212529" strokeWidth={2} dot={{ r: 3 }} />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      )}
      {data && <p className="hint">진한 막대가 고른 시간대예요. 앞으로 며칠 동안의 예측입니다.</p>}
    </div>
  )
}
