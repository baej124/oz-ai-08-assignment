// 상태 아이콘과 글자 (DESIGN 6 상태 문장). 색만으로 알리지 않는다.
import { statusTitle } from '../lib/ko'
import type { Alert, RobotSummary } from '../lib/types'

export type Tone = 'normal' | 'muted' | 'caution' | 'danger' | 'fallen'
export type IconKind = 'ring' | 'dot' | 'vbar' | 'triangle' | 'octagon' | 'hbar' | 'cross'

const BY_ALERT: Record<Alert, [IconKind, Tone]> = {
  warming_up: ['ring', 'muted'],
  battery_low: ['vbar', 'caution'],
  anomaly: ['triangle', 'caution'],
  fall_risk: ['octagon', 'danger'],
  fallen: ['hbar', 'fallen'],
  offline: ['cross', 'danger'],
}

export function statusLook(r: RobotSummary): [IconKind, Tone] {
  if (r.alert) return BY_ALERT[r.alert]
  if (!r.mode) return ['ring', 'muted']
  return ['dot', 'normal']
}

export function StatusIcon({ kind, size = 14 }: { kind: IconKind; size?: number }) {
  const s = size
  const common = { width: s, height: s, viewBox: '0 0 16 16', 'aria-hidden': true as const, focusable: false as const }
  switch (kind) {
    case 'ring':
      return <svg {...common}><circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" /></svg>
    case 'dot':
      return <svg {...common}><circle cx="8" cy="8" r="6" fill="currentColor" /></svg>
    case 'vbar':
      return <svg {...common}><rect x="5" y="1" width="6" height="14" fill="currentColor" /></svg>
    case 'triangle':
      return <svg {...common}><path d="M8 1.5L15 14.5H1z" fill="currentColor" /></svg>
    case 'octagon':
      return <svg {...common}><path d="M5 1h6l4 4v6l-4 4H5l-4-4V5z" fill="currentColor" /></svg>
    case 'hbar':
      return <svg {...common}><rect x="1" y="5" width="14" height="6" fill="currentColor" /></svg>
    case 'cross':
      return <svg {...common}><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="2.5" /></svg>
  }
}

export function StatusBadge({ robot }: { robot: RobotSummary }) {
  const [icon, tone] = statusLook(robot)
  return (
    <span className={`status ${tone}`}>
      <StatusIcon kind={icon} />
      {statusTitle(robot)}
    </span>
  )
}
