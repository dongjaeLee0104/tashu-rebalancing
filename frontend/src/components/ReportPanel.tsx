import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Report } from '../api/types'
import { SOURCE_LABEL } from './PlanPanel'

const ROWS: { key: keyof Report['summary']; label: string; color: string }[] = [
  { key: 'none', label: '재배치 안 함', color: '#adb5bd' },
  { key: 'base', label: SOURCE_LABEL.base, color: '#74c0fc' },
  { key: 'ai', label: SOURCE_LABEL.ai, color: '#845ef7' },
  { key: 'ai_safe', label: SOURCE_LABEL.ai_safe, color: '#5f3dc4' },
  { key: 'actual', label: SOURCE_LABEL.actual, color: '#ced4da' },
]
const STOCK_TEXT: Record<string, string> = { estimated: '과거 기록으로 추정', uniform: '모두 같게', live: '과거 기록으로 추정' }

export function ReportPanel({ report, loading, windowLabel }: { report: Report | null; loading: boolean; windowLabel: string }) {
  if (loading) return <div className="panel">한 달 동안 매일 계획을 세워 보고 실제 기록으로 계산하는 중… (처음 한 번은 1~2분 걸립니다)</div>
  if (!report) return null
  const s = report.summary
  const data = ROWS.map((r) => ({ ...r, lost: s[r.key].lost_rentals }))
  const ai = s.ai_safe
  const times = s.base.saved_rentals > 0 ? ai.saved_rentals / s.base.saved_rentals : null
  const p = report.params

  return (
    <div className="report">
      <div className="panel headline">
        <p className="lead">
          지난 {report.days}일 {windowLabel} 시간대에 AI 추천대로 옮겼다면, 자전거가 없어 못 빌린 대여를
          {' '}<b className="good">{ai.saved_rentals.toLocaleString()}건 ({ai.saved_pct}%)</b> 줄였습니다.
          {times !== null && times >= 1.5 && <> 평소 평균대로 옮길 때보다 <b>{times.toFixed(0)}배</b> 효과입니다.</>}
        </p>
      </div>

      <div className="cards">
        <div className="card">
          <div className="label">AI 추천으로 살린 대여</div>
          <div className="value good">{ai.saved_rentals.toLocaleString()}건<small> (−{ai.saved_pct}%)</small></div>
        </div>
        <div className="card">
          <div className="label">평소 평균대로 옮겼다면</div>
          <div className="value">{s.base.saved_rentals.toLocaleString()}건<small> (−{s.base.saved_pct}%)</small></div>
        </div>
        <div className="card">
          <div className="label">자전거 1대 옮길 때마다</div>
          <div className="value">{ai.saved_per_bike.toFixed(2)}건<small> 살림</small></div>
        </div>
        <div className="card">
          <div className="label">정답을 알았다면 (최대치)</div>
          <div className="value">−{s.actual.saved_pct}%<small> 까지 가능</small></div>
        </div>
      </div>

      <div className="panel">
        <h3>방식별 못 빌린 대여 (한 달 합계, 적을수록 좋음)</h3>
        <ResponsiveContainer width="100%" height={230}>
          <BarChart data={data} layout="vertical" margin={{ left: 10, right: 50 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" fontSize={11} />
            <YAxis type="category" dataKey="label" width={110} fontSize={12} />
            <Tooltip formatter={(v) => [`${Number(v).toLocaleString()}건`, '못 빌린 대여']} />
            <Bar dataKey="lost">
              {data.map((d) => <Cell key={d.key} fill={d.color} />)}
              <LabelList dataKey="lost" position="right" fontSize={11} formatter={(v) => Number(v).toLocaleString()} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <details className="panel conditions">
        <summary><b>어떻게 계산했나요?</b></summary>
        <p className="hint">
          모델이 배우지 않은 지난달을 하루씩 "오늘"이라고 생각하고, 그날 아침에 구할 수 있었던 정보(공개 이용 기록, 전날 날씨 예보)만으로
          예측과 계획을 만들었습니다. 그다음 실제 대여·반납 기록대로 1시간씩 자전거를 움직여, 자전거가 없어 못 빌린 건수를 셌습니다.
        </p>
        <p className="hint">
          모든 방식이 같은 조건입니다: 트럭 {p.trucks}대 × 한 번에 {p.capacity}대 × {p.rounds}번 왕복, 시작 재고는 {STOCK_TEXT[p.stock] ?? p.stock}
          (대여소당 평균 {p.base_stock}대). "정답을 알았다면"은 그날 일을 미리 안다고 가정한 최대치로, 예측이 좋아질수록 여기에 가까워집니다.
          재고를 추정하고 1시간 단위로 단순화했기 때문에, 숫자 자체보다 방식끼리의 비교로 보시는 게 맞습니다.
        </p>
      </details>
    </div>
  )
}
