import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { api } from './api/client'
import type {
  Forecast, LiveMeta, LiveWindow, Meta, Mode, PlanParams, PlanSource, Rebalance, Report, Station, TruckAdvice, Weather, WindowId,
} from './api/types'
import { PlanPanel, TRUCK_COLORS } from './components/PlanPanel'
import { RiskList } from './components/RiskList'
import { SummaryBar } from './components/SummaryBar'
import { RISK_COLOR, StationMap } from './components/StationMap'

// 그래프가 있는 화면(그래프 라이브러리가 커서)은 첫 화면이 뜬 뒤에 받는다
const loadCharts = {
  live: () => import('./components/LiveStationDetail').then((m) => ({ default: m.LiveStationDetail })),
  report: () => import('./components/ReportPanel').then((m) => ({ default: m.ReportPanel })),
  station: () => import('./components/StationDetail').then((m) => ({ default: m.StationDetail })),
  trucks: () => import('./components/TruckChart').then((m) => ({ default: m.TruckChart })),
}
const LiveStationDetail = lazy(loadCharts.live)
const ReportPanel = lazy(loadCharts.report)
const StationDetail = lazy(loadCharts.station)
const TruckChart = lazy(loadCharts.trucks)

const LIVE_WINDOWS: LiveWindow[] = ['am', 'day', 'pm']
const dowOf = (d: string) => (d ? '일월화수목금토'[new Date(d).getDay()] : '')
// 오류를 사람이 읽기 쉬운 문장으로 (서버가 준 한국어 설명이 있으면 함께)
const friendly = (what: string, e: Error) =>
  e.message.includes('Failed to fetch') || e.message.includes('NetworkError')
    ? '서버에 연결할 수 없어요. 백엔드 서버가 켜져 있는지 확인해 주세요.'
    : `${what}을(를) 불러오지 못했어요: ${e.message}`
const md = (d: string) => `${Number(d.slice(5, 7))}/${Number(d.slice(8))}`

export default function App() {
  // 두 가지 모드
  //  live  : 실시간 — 기상청 예보 + 실시간용 모델로 오늘 이후 예측 (운영팀이 쓰는 화면)
  //  replay: 성과 검증 — 모델이 학습하지 않은 지난 기간을 "오늘"처럼 재생해 실제 기록과 비교
  const [mode, setMode] = useState<Mode>('live')
  const [meta, setMeta] = useState<Meta | null>(null)
  const [liveMeta, setLiveMeta] = useState<LiveMeta | null>(null)
  const [liveError, setLiveError] = useState<string | null>(null)
  const [stations, setStations] = useState<Station[]>([])
  const [replayDate, setReplayDate] = useState('')
  const [replayWin, setReplayWin] = useState<WindowId>('am')
  const [liveDate, setLiveDate] = useState('')
  const [liveWin, setLiveWin] = useState<LiveWindow>('am')
  // 모자람 기준: 빠져나갈 대수로 볼 때(flow)와 실제 재고까지 볼 때(stock)는 숫자의 뜻이 달라 따로 둔다
  const [flowThreshold, setFlowThreshold] = useState(4)
  const [stockThreshold, setStockThreshold] = useState(2)
  const [forecast, setForecast] = useState<Forecast | null>(null)
  const [weather, setWeather] = useState<Weather | null>(null)
  const [showActual, setShowActual] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [tab, setTab] = useState<'risk' | 'plan' | 'report'>('risk')
  const [planParams, setPlanParams] = useState<PlanParams>({ base_stock: 2, trucks: 2, capacity: 20, rounds: 2, stock: 'estimated' })
  const [planSource, setPlanSource] = useState<PlanSource>('ai_safe')
  const [plan, setPlan] = useState<Rebalance | null>(null)
  const [planLoading, setPlanLoading] = useState(false)
  const [trucks, setTrucks] = useState<TruckAdvice | null>(null)
  const [truckManual, setTruckManual] = useState(false)   // false: 경로를 추천 트럭 수로 / true: 사용자가 고른 수로
  const [trucksLoading, setTrucksLoading] = useState(true)   // 처음엔 추천을 기다린다
  const [report, setReport] = useState<Report | null>(null)
  const [reportLoading, setReportLoading] = useState(false)

  const live = mode === 'live'
  const date = live ? liveDate : replayDate
  const win: WindowId = live ? liveWin : replayWin
  const liveStock = planParams.stock === 'live' && liveMeta?.stock_mode !== 'live' ? 'estimated' : planParams.stock
  const stockBasis = live && liveStock === 'live'
  const threshold = stockBasis ? stockThreshold : flowThreshold
  const setThreshold = stockBasis ? setStockThreshold : setFlowThreshold

  // 첫 화면이 뜬 뒤 쉬는 틈에 그래프 화면들도 미리 받아 둔다 (눌렀을 때 바로 보이게)
  useEffect(() => {
    const t = setTimeout(() => Object.values(loadCharts).forEach((f) => f().catch(() => {})), 1500)
    return () => clearTimeout(t)
  }, [])

  // 고른 대여소 표시는 화면의 빈 곳을 누르면 지운다 (지도 빈 곳은 StationMap 이 처리)
  // 버튼·입력칸·목록·대여소 카드·지도 안을 누른 것은 그대로 둔다
  useEffect(() => {
    if (!selected) return
    const onDocClick = (e: MouseEvent) => {
      const el = e.target as HTMLElement | null
      if (!el || el.closest('.leaflet-container, .detail, button, a, input, select, label, li')) return
      setSelected(null)
    }
    document.addEventListener('click', onDocClick)
    return () => document.removeEventListener('click', onDocClick)
  }, [selected])

  // 처음 한 번: 대여소, 성과 검증용 기간, 실시간 예보
  useEffect(() => {
    Promise.all([api.meta(), api.stations()])
      .then(([m, s]) => {
        setMeta(m)
        setStations(s)
        setReplayDate(m.dates.default)
        setFlowThreshold(m.risk_threshold)
      })
      .catch(() => setError(`서버에 연결할 수 없어요. 백엔드 서버가 켜져 있는지 확인해 주세요 (${api.baseUrl}).`))
    api.liveMeta()
      .then((m) => {
        setLiveMeta(m)
        if (m.stock_mode === 'live') setPlanParams((p) => ({ ...p, stock: 'live' }))
        if (m.stock_threshold) setStockThreshold(m.stock_threshold)
        if (m.slots.length) {
          setLiveDate(m.slots[0].date)
          setLiveWin(m.slots[0].window)
        }
      })
      .catch((e) => {
        setLiveError(e.message)
        setMode('replay')
      })
  }, [])

  // 실시간 모드에서 고른 날짜에 없는 시간대면 그날 첫 시간대로
  const liveDates = useMemo(() => [...new Set(liveMeta?.slots.map((s) => s.date) ?? [])], [liveMeta])
  const liveWinsOf = (d: string) => liveMeta?.slots.filter((s) => s.date === d).map((s) => s.window) ?? []
  const pickLiveDate = (d: string) => {
    setLiveDate(d)
    const ws = liveWinsOf(d)
    if (!ws.includes(liveWin) && ws.length) setLiveWin(ws[0])
  }

  // 모드가 바뀌면: 실시간에는 효과 리포트·실제값·비교용 계획 방식이 없음
  useEffect(() => {
    setSelected(null)
    setPlan(null)
    if (live) {
      setShowActual(false)
      if (tab === 'report') setTab('risk')
      if (planSource !== 'ai_safe' && planSource !== 'ai') setPlanSource('ai_safe')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode])

  // 예측 다시 받기
  useEffect(() => {
    if (!date) return
    setLoading(true)
    const req = live
      ? api.liveForecast(date, liveWin, threshold, liveStock).then((f) => { setForecast(f); setWeather(null) })
      : Promise.all([api.forecast(date, replayWin, threshold), api.weather(date)]).then(([f, w]) => { setForecast(f); setWeather(w) })
    req.then(() => setError(null)).catch((e) => setError(friendly('예측', e))).finally(() => setLoading(false))
  }, [live, date, liveWin, replayWin, threshold, liveStock])

  // 날짜·시간대·모드를 바꾸면 다시 추천 트럭 수를 따른다
  useEffect(() => setTruckManual(false), [live, date, liveWin, replayWin])

  // 추천 트럭 수가 나오면 경로도 그 수로 (사용자가 직접 고르기 전까지)
  useEffect(() => {
    if (!truckManual && trucks && trucks.recommended !== planParams.trucks)
      setPlanParams((p) => ({ ...p, trucks: trucks.recommended }))
  }, [trucks, truckManual, planParams.trucks])

  // 추천 수를 고르면 다시 '추천 따르기'로
  const pickTrucks = (n: number) => {
    setTruckManual(!trucks || n !== trucks.recommended)
    setPlanParams((p) => ({ ...p, trucks: n }))
  }

  // 재배치 탭
  useEffect(() => {
    if (!date || tab !== 'plan') return
    if (live && planSource !== 'ai_safe' && planSource !== 'ai') return
    // 추천 트럭 수를 기다렸다가 그 수로 한 번만 계산 (추천 실패면 지금 수로)
    if (!truckManual && (trucksLoading || (trucks && trucks.recommended !== planParams.trucks))) return
    setPlanLoading(true)
    let stale = false   // 늦게 온 예전 요청의 답은 버린다 (트럭 수를 빨리 바꿀 때)
    const req = live ? api.liveRebalance(date, liveWin, planSource, { ...planParams, stock: liveStock }) : api.rebalance(date, replayWin, planSource, planParams)
    req.then((p) => { if (!stale) setPlan(p) })
      .catch((e) => { if (!stale) setError(friendly('추천 경로', e)) })
      .finally(() => { if (!stale) setPlanLoading(false) })
    return () => { stale = true }
  }, [live, date, liveWin, replayWin, planSource, planParams, liveStock, tab, truckManual, trucksLoading, trucks])

  // 효과 리포트 탭 (성과 검증 모드만)
  useEffect(() => {
    if (live || tab !== 'report') return
    setReportLoading(true)
    api.report(replayWin, planParams)
      .then(setReport)
      .catch((e) => setError(friendly('한 달 효과', e)))
      .finally(() => setReportLoading(false))
  }, [live, replayWin, planParams, tab])

  // 필요한 트럭 수: 트럭 수만 바꿀 때는 다시 계산하지 않는다
  const { trucks: _t, ...truckKeyParams } = planParams
  const truckKey = JSON.stringify(truckKeyParams)
  useEffect(() => {
    if (!date) return
    if (live && !liveWinsOf(liveDate).includes(liveWin)) return
    const p = { ...planParams, stock: live ? liveStock : planParams.stock }
    const src = live && planSource !== 'ai_safe' && planSource !== 'ai' ? 'ai_safe' : planSource
    setTrucksLoading(true)
    setTrucks(null)
    const req = live ? api.liveTrucks(date, liveWin, src, p) : api.trucks(date, replayWin, src, p)
    req.then(setTrucks).catch(() => setTrucks(null)).finally(() => setTrucksLoading(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [live, date, liveWin, replayWin, planSource, truckKey, liveStock])

  const itemMap = useMemo(() => new Map(forecast?.items.map((i) => [i.id, i]) ?? []), [forecast])
  const stationMap = useMemo(() => new Map(stations.map((s) => [s.id, s])), [stations])
  const curWin = meta?.windows.find((w) => w.id === win)

  // 날씨 카드: 실시간은 예보(시간대 집계), 성과 검증은 그날 기록
  let temp: number | null = null
  let rain = 0
  let pop: number | null = null
  let snow = 0
  if (live) {
    const w = liveMeta?.weather.find((x) => x.date === date && x.window === liveWin)
    if (w) {
      temp = w.temp
      rain = w.precip
      pop = w.pop_max
      snow = w.snowfall
    }
  } else {
    const hs = weather?.hours.filter((h) => curWin && h.hour >= curWin.start && h.hour < curWin.end) ?? []
    temp = hs.length ? hs.reduce((a, h) => a + h.temp, 0) / hs.length : null
    rain = hs.reduce((a, h) => a + h.precip, 0)
  }

  return (
    <div className="app">
      <header>
        <div className="brand">
          <h1>타슈 선제 재배치 추천</h1>
          <span className="sub" title={live ? liveMeta?.model : meta?.model.name}>자전거가 모자랄 곳을 미리 알려주고, 트럭으로 옮길 경로를 추천합니다 · 타슈 운영팀 제안용 시제품</span>
        </div>
        <div className="mode-switch" role="tablist">
          <button className={live ? 'on' : ''} disabled={!liveMeta} title={liveError ?? ''} onClick={() => setMode('live')}>
            실시간
          </button>
          <button className={!live ? 'on' : ''} onClick={() => setMode('replay')}>
            성과 검증 <small>(지난 10월)</small>
          </button>
        </div>
        <div className="controls">
          <span className="step">① 언제?</span>
          {live ? (
            <div className="tabs" role="tablist" aria-label="날짜">
              {liveDates.map((d) => (
                <button key={d} className={d === liveDate ? 'on' : ''} onClick={() => pickLiveDate(d)}>
                  {md(d)}
                  <small>({dowOf(d)})</small>
                </button>
              ))}
            </div>
          ) : (
            <label>
              기준일
              <input type="date" value={replayDate} min={meta?.dates.min} max={meta?.dates.max}
                onChange={(e) => e.target.value && setReplayDate(e.target.value)} />
              <span className="dow">({dowOf(replayDate)})</span>
            </label>
          )}
          <div className="tabs" role="tablist" aria-label="시간대">
            {meta?.windows.filter((w) => !live || LIVE_WINDOWS.includes(w.id as LiveWindow)).map((w) => {
              const disabled = live && !liveWinsOf(liveDate).includes(w.id as LiveWindow)
              return (
                <button key={w.id} role="tab" aria-selected={w.id === win} className={w.id === win ? 'on' : ''} disabled={disabled}
                  onClick={() => (live ? setLiveWin(w.id as LiveWindow) : setReplayWin(w.id))}>
                  {w.label}
                  <small>{w.start}~{w.end}시</small>
                </button>
              )
            })}
          </div>
          <label title={stockBasis
            ? "지금 재고와 들어올 반납을 다 써도 이만큼 이상 모자랄 것으로 예측되면 '모자랄 곳'으로 표시합니다"
            : "이 시간대에 이만큼 이상 빠져나갈 것으로 예측되면 '모자랄 곳'으로 표시합니다"}>
            모자람 기준
            <input type="number" min={1} max={20} value={threshold}
              onChange={(e) => setThreshold(Math.max(1, Number(e.target.value)))} />
            대
          </label>
          {!live && (
            <label className="toggle">
              <input type="checkbox" checked={showActual} onChange={(e) => setShowActual(e.target.checked)} />
              지도에 실제 기록 보기
            </label>
          )}
        </div>
      </header>

      {error && (
        <div className="banner error">
          {error} <button className="pill" onClick={() => window.location.reload()}>다시 불러오기</button>
          <button className="close" onClick={() => setError(null)} aria-label="닫기">✕</button>
        </div>
      )}
      {liveError && !live && (
        <div className="banner warn">
          지금은 실시간 예측을 불러오지 못해 성과 검증 화면을 보여드려요. 잠시 뒤 다시 불러와 주세요. <small>({liveError})</small>
        </div>
      )}
      {live && liveMeta && (
        <div className="banner info">
          <b>실시간</b> · 날씨 {liveMeta.weather_source} ({liveMeta.weather_base_time.slice(5)} 발표)
          · 재고 {liveStock === 'live' ? (forecast?.stock_basis ?? `타슈 ${liveMeta.stock_time?.slice(11)} 기준`)
            : liveStock === 'estimated' ? `과거 기록으로 추정 (평균 ${planParams.base_stock}대)` : `모든 대여소 ${planParams.base_stock}대로 가정`}
          · 이용 기록 공개 데이터 {liveMeta.data_until}까지
        </div>
      )}
      {!live && <div className="banner replay"><b>성과 검증</b> · 모델이 학습하지 않은 기간을 "오늘"처럼 재생해, 예측과 재배치 효과를 실제 기록으로 확인합니다.</div>}

      <SummaryBar live={live} title={date ? `${md(date)} (${dowOf(date)}) ${curWin?.label ?? ''}` : '불러오는 중…'}
        sub={curWin ? (curWin.id === 'all' ? '하루 전체' : `${curWin.start}~${curWin.end}시`) : ''}
        weather={{ temp, rain, snow, pop }} forecast={forecast} liveMeta={liveMeta} threshold={threshold}
        trucks={trucks} trucksLoading={trucksLoading} onPlan={() => setTab('plan')} onRisk={() => setTab('risk')} />

      <main>
        <section className="map-wrap">
          <StationMap stations={stations} items={itemMap} showActual={showActual} threshold={threshold}
            selected={selected} onSelect={setSelected} tasks={tab === 'plan' ? plan?.tasks ?? [] : undefined}
            onClear={() => setSelected(null)} />
          {tab === 'plan' && plan ? (
            <div className="legend">
              <span><i className="ring" />③ 싣는 곳</span>
              <span><i className="square" style={{ background: '#495057' }} />③ 내리는 곳 <small>(같은 번호끼리 짝)</small></span>
              <span className="trucks">
                {[...new Set(plan.tasks.map((t) => t.truck))].map((t) => (
                  <em key={t} style={{ color: TRUCK_COLORS[(t - 1) % TRUCK_COLORS.length] }}>━ {t}호</em>
                ))}
              </span>
              <small>실선 = 싣고 가는 길(▲ 방향), 연한 점선 = 빈 차 이동</small>
            </div>
          ) : (
            <div className="legend">
              <span><i style={{ background: RISK_COLOR.shortage }} />자전거가 모자랄 곳</span>
              <span><i style={{ background: RISK_COLOR.surplus }} />자전거가 남을 곳</span>
              <span><i style={{ background: RISK_COLOR.normal }} />보통</span>
              <small>원이 클수록 더 많이 모자라거나 남아요</small>
            </div>
          )}
          {loading && <div className="loading">불러오는 중…</div>}
        </section>

        <aside>
          <Suspense fallback={<div className="panel">불러오는 중…</div>}>
          <div className="view-tabs" role="tablist">
            <button className={tab === 'risk' ? 'on' : ''} onClick={() => setTab('risk')}>② 모자랄 곳</button>
            <button className={tab === 'plan' ? 'on' : ''} onClick={() => setTab('plan')}>③ 트럭 추천 경로</button>
            {!live && <button className={tab === 'report' ? 'on' : ''} onClick={() => setTab('report')}>한 달 효과</button>}
          </div>
          {tab === 'plan' && (
            <TruckChart advice={trucks} loading={trucksLoading} current={planParams.trucks}
              onPick={pickTrucks} />
          )}
          {tab === 'plan' && (
            <PlanPanel live={live} liveStock={liveMeta?.stock_mode === 'live'} plan={plan} loading={planLoading} params={planParams} source={planSource}
              recommended={trucks?.recommended ?? null} truckManual={truckManual} onAutoTrucks={() => setTruckManual(false)}
              onParams={(p) => { if (p.trucks !== planParams.trucks) setTruckManual(!trucks || p.trucks !== trucks.recommended); setPlanParams(p) }}
              onSource={setPlanSource} onSelect={setSelected} selected={selected} />
          )}
          {tab === 'report' && !live && <ReportPanel report={report} loading={reportLoading} windowLabel={curWin?.label ?? ''} />}
          {tab !== 'report' && selected && live && (
            <LiveStationDetail id={selected} date={liveDate} window={liveWin} item={itemMap.get(selected)}
              onClose={() => setSelected(null)} autoScroll={tab !== 'plan'} />
          )}
          {tab !== 'report' && selected && !live && curWin && (
            <StationDetail id={selected} date={replayDate} windowRange={[curWin.start, curWin.end]} item={itemMap.get(selected)}
              onClose={() => setSelected(null)} autoScroll={tab !== 'plan'} />
          )}
          {tab === 'risk' && forecast && (
            <RiskList items={forecast.items} stockBasis={forecast.risk_basis === 'stock'} stations={stationMap} selected={selected} onSelect={setSelected}
              stockTitle={live && liveStock === 'live' ? `타슈 실시간 재고 (${liveMeta?.stock_time?.slice(11)} 기준)` : undefined} />
          )}
          <p className="note">
            {live
              ? '숫자는 그 시간대에 "빌려가는 수 − 반납되는 수" 예측입니다. 날씨 예보, 공개 이용 기록, 요일·공휴일만 보고 예측합니다. 지도에서 원을 누르면 그 대여소의 며칠치 예측이 나옵니다.'
              : '모델이 배우지 않은 지난 10월을 하루씩 "오늘"처럼 다시 돌려 보고, 실제 기록과 비교합니다. "실제"는 그날 실제로 일어난 값입니다.'}
          </p>
          </Suspense>
        </aside>
      </main>
    </div>
  )
}
