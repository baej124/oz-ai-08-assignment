// 원격 명령 버튼 (SPEC 8.3, DESIGN 6 버튼). 조회자에게는 보이지 않는다.
import { commandStatusText, useCommands } from '../lib/commands'
import { ACTION_KO, commandBlocked } from '../lib/ko'
import type { Action, RobotSummary } from '../lib/types'

const BUTTONS: Action[] = ['stop', 'resume', 'return_to_dock']

export function CommandButtons({ robot }: { robot: RobotSummary }) {
  const { send, last, error } = useCommands(robot.id)
  const status = commandStatusText(robot.name, last && last.action !== 'goto' ? last : undefined, error)
  return (
    <div className="commands">
      {BUTTONS.map((a) => {
        const blocked = commandBlocked(robot, a)
        return (
          <button
            key={a}
            type="button"
            className="btn"
            disabled={!!blocked}
            title={blocked ?? undefined}
            aria-describedby={blocked ? `why-${a}` : undefined}
            onClick={() => void send(a)}
          >
            {ACTION_KO[a]}
            {blocked && <span id={`why-${a}`} className="sr-only">: {blocked}</span>}
          </button>
        )
      })}
      <span className="cmd-status" role="status" aria-live="polite">{status}</span>
    </div>
  )
}
