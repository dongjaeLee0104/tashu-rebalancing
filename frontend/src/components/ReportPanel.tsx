import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Report } from '../api/types'

const ROWS: { key: keyof Report['summary']; label: string; color: string }[] = [
  { key: 'none', label: '재배치 안 함', color: '#adb5bd' },
  { key: 'base', label: '평균 방식', color: '#74c0fc' },
  { key: 'ai_hourly', label: 'AI 1시간 모델', color: '#b197fc' },
  { key: 'ai', label: 'AI 시간대 모델', color: '#845ef7' },
  { key: 'ai_safe', label: 'AI 넉넉하게', color: '#5f3dc4' },
  { key: 'actual', label: '실제값(상한)', color: '#ced4da' },
]

export function ReportPanel({ report, loading, windowLabel }: { report: Report | null; loading: boolean; windowLabel: string }) {
  if (loading) return <div className="panel">한 달치 시뮬레이션 계산 중… (처음 한 번은 몇 초 걸립니다)</div>
  if (!report) return null
  const s = report.summary
  const data = ROWS.map((r) => ({ ...r, lost: s[r.key].lost_rentals }))
  const best = s.ai_safe
  const aiVsBase = best.saved_rentals - s.base.saved_rentals

  return (
    <div className="report">
      <div className="panel">
        <h3>{report.days}일 동안 {windowLabel} 시간대 재배치 효과</h3>
        <p className="hint">
          같은 조건(트럭 {report.params.trucks}대 × {report.params.capacity}대 × {report.params.rounds}회,
          평균 재고 {report.params.base_stock}대, 재고 {report.params.stock === 'estimated' ? '과거 기록으로 추정' : '모두 같게'})에서 계획 방식만 바꿔, 실제 대여 기록으로 "놓친 대여"를 계산했습니다.
        </p>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={data} layout="vertical" margin={{ left: 10, right: 50 }}>
            <CartesianGrid strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" fontSize={11} />
            <YAxis type="category" dataKey="label" width={100} fontSize={12} />
            <Tooltip formatter={(v) => `${Number(v).toLocaleString()}건`} />
            <Bar dataKey="lost" name="놓친 대여">
              {data.map((d) => <Cell key={d.key} fill={d.color} />)}
              <LabelList dataKey="lost" position="right" fontSize={11} formatter={(v) => Number(v).toLocaleString()} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="cards">
        <div className="card">
          <div className="label">AI로 줄인 놓친 대여</div>
          <div className="value good">−{best.saved_pct}%<small> ({best.saved_rentals.toLocaleString()}건)</small></div>
        </div>
        <div className="card">
          <div className="label">평균 방식보다 더 줄인 건수</div>
          <div className="value">{aiVsBase >= 0 ? '+' : ''}{aiVsBase.toLocaleString()}건</div>
        </div>
        <div className="card">
          <div className="label">첫 버전(1시간 모델) 대비</div>
          <div className="value">{(best.saved_pct - s.ai_hourly.saved_pct) >= 0 ? '+' : ''}{(best.saved_pct - s.ai_hourly.saved_pct).toFixed(1)}%p</div>
        </div>
        <div className="card">
          <div className="label">상한까지 남은 여지</div>
          <div className="value">{(s.actual.saved_pct - best.saved_pct).toFixed(1)}%p</div>
        </div>
      </div>
      <p className="note">
        "실제값(상한)"은 그날 무슨 일이 일어날지 미리 안다고 가정한 계획입니다. AI 예측이 좋아질수록 이 값에 가까워집니다.
        재고 가정과 시간당 집계로 인한 단순화가 있어 절대값보다 방식 간 비교로 보시는 게 맞습니다.
      </p>
    </div>
  )
}
