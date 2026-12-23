// 작업 로그 `/logs` (DESIGN 5.4). 필터는 주소에 남긴다.
import { Fragment, useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import { channelKo, dateTimeText, FAULT_KO, jointKo, KIND_KO, LEVEL_KO, pct } from '../lib/ko'
import { useLive } from '../lib/live'
import type { Anomaly, LogEntry } from '../lib/types'

const PERIODS: Record<string, { label: string; ms: number | null }> = {
  all: { label: '전체', ms: null },
  '10m': { label: '최근 10분', ms: 10 * 60 * 1000 },
  '1h': { label: '최근 1시간', ms: 60 * 60 * 1000 },
  '24h': { label: '최근 24시간', ms: 24 * 60 * 60 * 1000 },
}

export function Logs() {
  const s = useLive()
  const [params, setParams] = useSearchParams()
  const robot = params.get('robot') ?? ''
  const kind = params.get('kind') ?? ''
  const level = params.get('level') ?? ''
  const period = params.get('period') ?? 'all'
  const [items, setItems] = useState<LogEntry[]>([])
  const [cursor, setCursor] = useState<number | string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState<number | string | null>(null)
  const names = new Map(s.robots.map((r) => [r.id, r.name]))

  const query = useCallback(
    (c: number | string | null) => {
      const q = new URLSearchParams({ limit: '50' })
      if (robot) q.set('robot_id', robot)
      if (kind) q.set('kind', kind)
      if (level) q.set('level', level)
      const ms = PERIODS[period]?.ms
      if (ms) q.set('since', new Date(Date.now() - ms).toISOString())
      if (c !== null) q.set('cursor', String(c))
      return `/api/logs?${q}`
    },
    [robot, kind, level, period],
  )

  useEffect(() => {
    let alive = true
    api<{ items: LogEntry[]; next_cursor: number | null }>(query(null))
      .then((r) => {
        if (!alive) return
        setItems(r.items)
        setCursor(r.next_cursor)
        setError(null)
      })
      .catch((e) => alive && setError(e instanceof ApiError ? e.message : '불러오지 못했습니다.'))
    return () => {
      alive = false
    }
  }, [query])

  async function more() {
    if (cursor === null) return
    try {
      const r = await api<{ items: LogEntry[]; next_cursor: number | null }>(query(cursor))
      setItems((old) => [...old, ...r.items])
      setCursor(r.next_cursor)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '불러오지 못했습니다.')
    }
  }

  function set(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <main className="block">
      <h1 className="title">작업 로그</h1>
      <div className="filters">
        <label>
          로봇
          <select value={robot} onChange={(e) => set('robot', e.target.value)}>
            <option value="">전체</option>
            {s.robots.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </label>
        <label>
          종류
          <select value={kind} onChange={(e) => set('kind', e.target.value)}>
            <option value="">전체</option>
            {Object.entries(KIND_KO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>
          수준
          <select value={level} onChange={(e) => set('level', e.target.value)}>
            <option value="">전체</option>
            {Object.entries(LEVEL_KO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>
          기간
          <select value={period} onChange={(e) => set('period', e.target.value === 'all' ? '' : e.target.value)}>
            {Object.entries(PERIODS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
        </label>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {items.length === 0 && !error ? (
        <p className="muted">조건에 맞는 기록이 없습니다. 필터를 바꿔 보세요.</p>
      ) : (
        <table>
          <thead>
            <tr><th style={{ width: 150 }}>시각</th><th style={{ width: 64 }}>로봇</th><th style={{ width: 110 }}>종류</th><th>내용</th></tr>
          </thead>
          <tbody>
            {items.map((l) => {
              const aid = l.kind === 'anomaly' ? (l.data?.anomaly_id as number | undefined) : undefined
              return (
                <Fragment key={l.id}>
                  <tr className={`lv-${l.level}`}>
                    <td className="num">{dateTimeText(l.created_at)}</td>
                    <td>{l.robot_id ? names.get(l.robot_id) ?? l.robot_id : '-'}</td>
                    <td>{KIND_KO[l.kind] ?? l.kind}{l.level !== 'info' ? ` · ${LEVEL_KO[l.level]}` : ''}</td>
                    <td>
                      {aid ? (
                        <button type="button" className="row-btn" aria-expanded={open === l.id} onClick={() => setOpen(open === l.id ? null : l.id)}>
                          {l.message} {open === l.id ? '▴' : '▾ 근거 보기'}
                        </button>
                      ) : (
                        l.message
                      )}
                    </td>
                  </tr>
                  {open === l.id && aid && (
                    <tr>
                      <td colSpan={4}><Evidence id={aid} /></td>
                    </tr>
                  )}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      )}
      {cursor !== null && (
        <p style={{ marginTop: 12 }}>
          <button className="btn" type="button" onClick={() => void more()}>더 보기</button>
        </p>
      )}
    </main>
  )
}

const INSPECT: Record<string, string> = {
  motor_weak: '해당 관절 모터의 출력과 배선을 점검하세요.',
  joint_friction: '해당 관절의 이물질과 윤활 상태를 점검하세요.',
  imu_bias: '자세 센서(IMU)의 장착 상태와 보정 값을 점검하세요.',
  push: '충돌이나 외부 충격이 있었는지 현장 기록을 확인하세요.',
  unknown: '원인을 특정하지 못했습니다. 오차가 큰 센서부터 확인하세요.',
}

function Evidence({ id }: { id: number }) {
  const [a, setA] = useState<Anomaly | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    api<Anomaly>(`/api/anomalies/${id}`).then(setA).catch((e) => setErr(e instanceof ApiError ? e.message : '불러오지 못했습니다.'))
  }, [id])
  if (err) return <p className="err">{err}</p>
  if (!a) return <p className="muted">불러오는 중입니다.</p>
  const ev = a.evidence ?? {}
  return (
    <div className="evidence small">
      <p>
        판정: <strong>{a.fault_class ? FAULT_KO[a.fault_class] : '분석 중'}</strong>
        {a.suspect_joint ? ` · 의심 관절 ${jointKo(a.suspect_joint)}` : ''} · 최고 이상 점수 {a.peak_anomaly.toFixed(2)} · 최고 낙상 확률 {pct(a.peak_fall_prob)}
        {a.fell ? ' · 넘어짐' : ''}
      </p>
      {ev.fault_probs && (
        <p>원인 후보: {Object.entries(ev.fault_probs).sort((x, y) => y[1] - x[1]).map(([k, v]) => `${FAULT_KO[k] ?? k} ${pct(v)}`).join(', ')}</p>
      )}
      {ev.top_channels && <p>오차가 큰 센서: {ev.top_channels.map((c) => channelKo(c.channel)).join(', ')}</p>}
      <p>점검 안내: {INSPECT[a.fault_class ?? 'unknown'] ?? INSPECT.unknown}</p>
    </div>
  )
}
