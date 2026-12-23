// 큰 상태 문장: 아이콘 + 제목 + 원인 한 문장 (DESIGN 6 상태 문장).
import { minutesText, statusCause, statusTitle } from '../lib/ko'
import type { RobotSummary } from '../lib/types'
import { statusLook, StatusIcon } from './Status'

export function StatusSentence({ robot }: { robot: RobotSummary }) {
  const [icon, tone] = statusLook(robot)
  const urgent = robot.alert === 'fall_risk' || robot.alert === 'fallen' || robot.alert === 'offline'
  return (
    <div className="main">
      <div aria-live={urgent ? 'assertive' : 'polite'} aria-atomic>
        <h2 className={`state-title ${tone === 'normal' ? '' : tone}`}>
          <StatusIcon kind={icon} size={22} />
          {statusTitle(robot)}
        </h2>
        <p>{statusCause(robot)}</p>
      </div>
    </div>
  )
}

export function Facts({ robot }: { robot: RobotSummary }) {
  const b = robot.battery
  return (
    <dl className="facts small">
      <dt className="muted">배터리</dt>
      <dd className="num" style={{ margin: 0 }}>
        {b ? `${b.percent.toFixed(0)}%` : '-'} {b?.time_left_s ? `· ${minutesText(b.time_left_s)}` : ''}
      </dd>
      <dt className="muted">위치</dt>
      <dd className="num" style={{ margin: 0 }}>
        {robot.pose ? `(${robot.pose.x.toFixed(1)}, ${robot.pose.y.toFixed(1)}) m` : '-'}
      </dd>
      <dt className="muted">속도</dt>
      <dd className="num" style={{ margin: 0 }}>{robot.velocity ? `${robot.velocity.vx.toFixed(2)} m/s` : '-'}</dd>
      <dt className="muted" />
      <dd className="muted" style={{ margin: 0, maxWidth: 220 }}>시연용 배터리 모델이며 실제 소모 시간과 다릅니다.</dd>
    </dl>
  )
}
