import { taskShort } from '../lib/ko'
import { live, useLive } from '../lib/live'
import { BatteryBar } from './Battery'
import { StatusBadge } from './Status'

export function RobotList() {
  const s = useLive()
  return (
    <ul className="robot-list" aria-label="로봇 목록">
      {s.robots.map((r) => (
        <li key={r.id}>
          <button
            type="button"
            className="robot-row"
            aria-pressed={s.selected === r.id}
            onClick={() => live.select(r.id)}
          >
            <span className="nm">{r.name}</span>
            <span>
              <StatusBadge robot={r} />
              <br />
              <span className="small muted">{taskShort(r)}</span>
            </span>
            <BatteryBar robot={r} />
          </button>
        </li>
      ))}
    </ul>
  )
}
