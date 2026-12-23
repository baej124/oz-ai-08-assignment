// 원인 후보 막대 (DESIGN 2: 고장 종류는 색이 아니라 이름과 막대 길이로).
import { FAULT_KO, pct } from '../lib/ko'

export function CauseBars({ probs }: { probs: Record<string, number> | null | undefined }) {
  if (!probs) return <p className="muted">AI 판정을 기다리는 중입니다.</p>
  const rows = Object.entries(probs).sort((a, b) => b[1] - a[1])
  return (
    <ul className="causes" aria-label="원인 후보">
      {rows.map(([k, v], i) => (
        <li key={k} className={`cause${i === 0 && k !== 'normal' ? ' top' : ''}`}>
          <span>{FAULT_KO[k] ?? k}</span>
          <span className="track" aria-hidden>
            <span style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%` }} />
          </span>
          <span className="num r" style={{ textAlign: 'right' }}>{pct(v)}</span>
        </li>
      ))}
    </ul>
  )
}
