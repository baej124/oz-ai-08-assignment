// 모델 성능 `/model` (DESIGN 5.5). 목표에 못 미친 지표도 숨기지 않는다.
import { FAULT_KO, pct } from '../lib/ko'
import { useApi } from '../lib/useApi'

interface Target { task: string; metric: string; target: string; value: number; met: boolean }
interface Metrics {
  metrics: {
    windows: number
    episodes: number
    targets: Target[]
    classification: { labels: string[]; confusion: number[][]; macro_f1: number }
    anomaly: {
      auroc_by_class: Record<string, number>
      detection: Record<string, { rate: number; median_delay_s: number }>
      false_alarm_per_10min: number
      normal_minutes: number
      false_alarm_events: number
    }
    fall: {
      model: Record<string, { recall: number; median_lead_s: number; fall_episodes: number } | number>
      tilt_rule: Record<string, { recall: number; median_lead_s: number; fall_episodes: number } | number>
    }
    limitations: string[]
  }
  export?: { latency_4_robots: { p95_ms: number } }
}

function fmt(v: number, metric: string): string {
  return metric.includes('오경보') ? `${v.toFixed(2)}건` : v.toFixed(3)
}

export function Model() {
  const { data, error } = useApi<Metrics>('/api/metrics')
  if (error) return <main className="block"><p className="err">{error}</p></main>
  if (!data) return <main className="block"><p className="muted">불러오는 중입니다.</p></main>
  const m = data.metrics
  const labels = m.classification.labels
  const fallRow = (k: 'fault' | 'push') => {
    const a = m.fall.model[k] as { recall: number; median_lead_s: number; fall_episodes: number }
    const b = m.fall.tilt_rule[k] as { recall: number; median_lead_s: number; fall_episodes: number }
    return { a, b }
  }
  return (
    <main>
      <section className="block">
        <h1 className="title">모델 성능</h1>
        <p className="muted">
          시뮬레이션 테스트셋 에피소드 {m.episodes}개, 윈도우 {m.windows.toLocaleString()}개로 평가했습니다. 임계값은 검증셋으로만 정했습니다.
        </p>
      </section>
      <section className="block">
        <h2 className="section-title">목표와 결과</h2>
        <table>
          <thead><tr><th>과제</th><th>지표</th><th className="r">목표</th><th className="r">결과</th><th>판정</th></tr></thead>
          <tbody>
            {m.targets.map((t) => (
              <tr key={t.metric}>
                <td>{t.task}</td>
                <td>{t.metric}</td>
                <td className="r num">{t.target.replace('>=', '≥').replace('<=', '≤')}</td>
                <td className="r num">{fmt(t.value, t.metric)}</td>
                <td className={t.met ? '' : 'unmet'}>{t.met ? '달성' : '▲ 목표 미달'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="block detail-grid">
        <div>
          <h2 className="section-title">고장 분류 혼동 행렬 (윈도우 수)</h2>
          <table>
            <thead>
              <tr><th>실제 \ 예측</th>{labels.map((l) => <th key={l} className="r">{FAULT_KO[l]}</th>)}</tr>
            </thead>
            <tbody>
              {m.classification.confusion.map((row, i) => (
                <tr key={labels[i]}>
                  <th>{FAULT_KO[labels[i]]}</th>
                  {row.map((v, j) => <td key={j} className="r num" style={i === j ? { fontWeight: 600 } : undefined}>{v.toLocaleString()}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div>
          <h2 className="section-title">고장 종류별 이상 감지</h2>
          <table>
            <thead><tr><th>고장</th><th className="r">AUROC</th><th className="r">감지율</th><th className="r">감지까지 (중앙값)</th></tr></thead>
            <tbody>
              {Object.entries(m.anomaly.detection).map(([k, d]) => (
                <tr key={k}>
                  <td>{FAULT_KO[k]}</td>
                  <td className="r num">{m.anomaly.auroc_by_class[k]?.toFixed(3)}</td>
                  <td className="r num">{pct(d.rate)}</td>
                  <td className="r num">{d.median_delay_s.toFixed(2)}초</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">
            정상 주행 {m.anomaly.normal_minutes.toFixed(1)}분 동안 오경보 이벤트 {m.anomaly.false_alarm_events}건 (10분당 {m.anomaly.false_alarm_per_10min.toFixed(2)}건). 오경보는 주로 멈춤·제자리 회전에서 걷기로 바뀌는 순간에 났습니다.
          </p>
        </div>
      </section>
      <section className="block">
        <h2 className="section-title">낙상 예측: 모델과 단순 기울기 규칙 비교</h2>
        <table>
          <thead><tr><th>낙상 원인</th><th className="r">낙상 수</th><th className="r">모델 Recall</th><th className="r">모델 선행 시간</th><th className="r">기울기 규칙 Recall</th><th className="r">규칙 선행 시간</th></tr></thead>
          <tbody>
            {(['fault', 'push'] as const).map((k) => {
              const { a, b } = fallRow(k)
              return (
                <tr key={k}>
                  <td>{k === 'fault' ? '고장' : '외부 충격'}</td>
                  <td className="r num">{a.fall_episodes}</td>
                  <td className="r num">{pct(a.recall)}</td>
                  <td className="r num">{a.median_lead_s.toFixed(2)}초</td>
                  <td className="r num">{pct(b.recall)}</td>
                  <td className="r num">{b.median_lead_s.toFixed(2)}초</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {data.export && <p className="small muted">로봇 4대 묶음 추론 지연 p95 {data.export.latency_4_robots.p95_ms.toFixed(2)} ms (CPU).</p>}
      </section>
      <section className="block">
        <h2 className="section-title">한계</h2>
        <ul>
          {m.limitations.map((l) => <li key={l}>{l}</li>)}
          <li>실시간 관제에서도 고장이 없는 로봇에 오경보가 납니다. 숨기지 않고 화면에 그대로 보여줍니다.</li>
        </ul>
      </section>
    </main>
  )
}
