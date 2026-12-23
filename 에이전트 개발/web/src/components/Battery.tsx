import type { RobotSummary } from '../lib/types'

export function BatteryBar({ robot }: { robot: RobotSummary }) {
  const p = robot.battery?.percent
  if (p === undefined || p === null) return <span className="muted small">-</span>
  const low = p < 20
  return (
    <span className="battery" aria-label={`배터리 ${p.toFixed(0)}%${low ? ', 부족' : ''}`}>
      <span className="num small" style={{ color: low ? 'var(--caution)' : undefined }}>
        {low ? '부족 ' : ''}
        {p.toFixed(0).padStart(3, '\u2007')}%
      </span>
      <span className={`bar${low ? ' low' : ''}`} aria-hidden>
        <span style={{ width: `${Math.max(0, Math.min(100, p))}%` }} />
      </span>
    </span>
  )
}
