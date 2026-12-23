// 로봇 상세 `/robots/:id` (DESIGN 5.3): 지금 상태 → 원인 후보 → 근거 → 지난 일.
import { useEffect, useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'
import { FallChart, ScoreChart } from '../components/AiCharts'
import { CauseBars } from '../components/Causes'
import { CommandButtons } from '../components/Commands'
import { Footfall } from '../components/Footfall'
import { LineChart } from '../components/LineChart'
import { RobotFigure } from '../components/RobotFigure'
import { Facts, StatusSentence } from '../components/StatusSentence'
import { DISPLAY_LEGS, FAULT_KO, jointKo, LEG_KO, pct, SIM_JOINTS, timeText } from '../lib/ko'
import { FOOTFALL_S, live, useLive } from '../lib/live'
import type { Anomaly, LogEntry } from '../lib/types'
import { useApi } from '../lib/useApi'

export function RobotDetail({ canCommand }: { canCommand: boolean }) {
  const { id = '' } = useParams()
  const s = useLive()
  useEffect(() => live.select(id), [id])
  const robot = s.robots.find((r) => r.id === id) ?? null
  const events = useApi<{ items: Anomaly[] }>(`/api/anomalies?robot_id=${id}&limit=20`)
  const logs = useApi<{ items: LogEntry[] }>(`/api/logs?robot_id=${id}&limit=20`)
  const tEnd = s.frames.length ? s.frames[s.frames.length - 1].t : 0
  const ev = robot?.event ?? null
  const probs = ev?.fault_probs ?? s.detail?.ai?.fault_probs ?? null
  const suspect = ev?.suspect_joint ?? null

  const torque = useMemo(() => {
    const xs = s.frames.map((f) => f.t - tEnd)
    const out: Record<string, number[][]> = {}
    let lo = 0
    let hi = 0
    for (const leg of DISPLAY_LEGS) {
      const iThigh = SIM_JOINTS.indexOf(`${leg}_thigh`)
      const iCalf = SIM_JOINTS.indexOf(`${leg}_calf`)
      const calf = s.frames.map((f) => f.tau[iCalf])
      const thigh = s.frames.map((f) => f.tau[iThigh])
      for (const v of [...calf, ...thigh]) {
        lo = Math.min(lo, v)
        hi = Math.max(hi, v)
      }
      out[leg] = [xs, calf, thigh]
    }
    const m = Math.ceil(Math.max(Math.abs(lo), Math.abs(hi), 5) / 5) * 5
    return { series: out, range: [-m, m] as [number, number] }
  }, [s.frames, tEnd])

  if (!robot) return <main className="block"><p className="muted">로봇 데이터를 기다리는 중입니다.</p></main>
  return (
    <main>
      <section className="block">
        <p className="small"><Link to="/">← 관제 화면</Link></p>
        <h1 className="title">{robot.name} 상세</h1>
        <div className="sentence">
          <StatusSentence robot={robot} />
          <Facts robot={robot} />
        </div>
        {canCommand && <CommandButtons robot={robot} />}
      </section>
      <section className="block">
        <h2 className="section-title">발자국 기록과 AI 판정 (최근 {FOOTFALL_S}초)</h2>
        <Footfall frames={s.frames} ai={s.ai} seconds={FOOTFALL_S} />
        <div className="detail-grid">
          <ScoreChart ai={s.ai} tEnd={tEnd} seconds={FOOTFALL_S} />
          <FallChart ai={s.ai} tEnd={tEnd} />
        </div>
      </section>
      <section className="block detail-grid">
        <div>
          <h2 className="section-title">원인 후보</h2>
          <p className="small muted" style={{ marginBottom: 8 }}>
            {ev ? (ev.fault_class ? '이상 이벤트 동안의 평균 확률입니다.' : '분석 중: 이벤트가 열린 뒤 1초 동안 확률을 모읍니다.') : '지금 이상 이벤트가 없습니다. 최근 판정의 확률입니다.'}
          </p>
          <CauseBars probs={probs} />
        </div>
        <div>
          <h2 className="section-title">의심 관절</h2>
          <RobotFigure suspect={suspect} />
        </div>
      </section>
      <section className="block">
        <h2 className="section-title">관절 토크 (N·m)</h2>
        <p className="small muted">무릎은 파란 실선, 허벅지는 회색 실선. 네 다리의 세로축 범위가 같습니다.</p>
        <div className="torques">
          {DISPLAY_LEGS.map((leg) => (
            <div key={leg}>
              <div className="small">{LEG_KO[leg]}</div>
              <LineChart
                data={torque.series[leg]}
                series={[
                  { label: '무릎', color: 'var(--signal)' },
                  { label: '허벅지', color: 'var(--ink-muted)' },
                ]}
                yLabel="토크 (N·m)"
                xLabel="시간 (초, 0 = 지금)"
                yRange={torque.range}
                xRange={[-FOOTFALL_S, 0]}
                height={120}
                ariaLabel={`${LEG_KO[leg]} 무릎과 허벅지 토크`}
              />
            </div>
          ))}
        </div>
      </section>
      <section className="block detail-grid">
        <div>
          <h2 className="section-title">이상 이벤트</h2>
          {events.data?.items.length ? (
            <table>
              <thead><tr><th>시각</th><th>판정</th><th className="r">최고 점수</th></tr></thead>
              <tbody>
                {events.data.items.map((a) => (
                  <tr key={a.id}>
                    <td className="num">{timeText(a.opened_at)}</td>
                    <td>
                      {a.fault_class ? FAULT_KO[a.fault_class] : '분석 중'}
                      {a.suspect_joint ? ` · ${jointKo(a.suspect_joint)}` : ''}
                      {a.fault_confidence !== null ? ` (${pct(a.fault_confidence)})` : ''}
                      {a.fell ? ' · 넘어짐' : ''}
                    </td>
                    <td className="r num">{a.peak_anomaly.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted">이 로봇의 이상 이벤트가 없습니다.</p>
          )}
        </div>
        <div>
          <h2 className="section-title">최근 로그</h2>
          {logs.data?.items.length ? (
            <ol className="small" style={{ listStyle: 'none', padding: 0 }}>
              {logs.data.items.map((l) => (
                <li key={l.id} className={`lv-${l.level}`}>
                  <span className="num muted">{timeText(l.created_at)}</span> {l.message}
                </li>
              ))}
            </ol>
          ) : (
            <p className="muted">조건에 맞는 기록이 없습니다.</p>
          )}
        </div>
      </section>
    </main>
  )
}
