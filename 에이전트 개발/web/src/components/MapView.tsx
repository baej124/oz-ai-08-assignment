// 창고 지도 (DESIGN 6 지도). SVG, 1 m 격자, 순찰 경로, 최근 60초 자취, 로봇 아이콘.
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { commandStatusText, useCommands } from '../lib/commands'
import { setGotoTarget, useGotoTarget } from '../lib/goto'
import { commandBlocked, josa, MODE_KO } from '../lib/ko'
import { live, useLive } from '../lib/live'
import type { MapInfo, Pose, RobotSummary } from '../lib/types'
import { statusLook, StatusIcon } from './Status'

const reduceMotion = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

function lerpAngle(a: number, b: number, k: number): number {
  let d = b - a
  while (d > Math.PI) d -= 2 * Math.PI
  while (d < -Math.PI) d += 2 * Math.PI
  return a + d * k
}

function usePoses(): Map<string, Pose> {
  const s = useLive()
  const [now, setNow] = useState(() => performance.now())
  useEffect(() => {
    if (reduceMotion) return
    let id = 0
    const loop = () => {
      setNow(performance.now())
      id = requestAnimationFrame(loop)
    }
    id = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(id)
  }, [])
  const out = new Map<string, Pose>()
  const span = Math.max(50, s.fleetAt - s.prevFleetAt)
  const k = reduceMotion ? 1 : Math.min(1, Math.max(0, (now - s.fleetAt) / span))
  for (const r of s.robots) {
    if (!r.pose) continue
    const p = s.prevRobots.get(r.id)?.pose
    if (!p || !r.connected) {
      out.set(r.id, r.pose)
      continue
    }
    out.set(r.id, {
      x: p.x + (r.pose.x - p.x) * k,
      y: p.y + (r.pose.y - p.y) * k,
      yaw: lerpAngle(p.yaw, r.pose.yaw, k),
    })
  }
  return out
}

function where(map: MapInfo, p: Pose): string {
  const h = p.x < map.width / 3 ? '왼쪽' : p.x > (2 * map.width) / 3 ? '오른쪽' : '가운데'
  const v = p.y > (2 * map.height) / 3 ? '위' : p.y < map.height / 3 ? '아래' : ''
  return `창고 ${h}${v ? ' ' + v : ''}`
}

export function MapView({ map, canCommand }: { map: MapInfo; canCommand: boolean }) {
  const s = useLive()
  const poses = usePoses()
  const svgRef = useRef<SVGSVGElement>(null)
  const [ppm, setPpm] = useState(24)
  const target = useGotoTarget()
  const setTarget = setGotoTarget
  const selected = s.robots.find((r) => r.id === s.selected) ?? null
  const W = map.width
  const H = map.height
  const Y = (y: number) => H - y

  useEffect(() => {
    const el = svgRef.current
    if (!el) return
    // preserveAspectRatio="meet"이므로 실제 배율은 가로·세로 중 작은 쪽이다.
    const ro = new ResizeObserver(() => setPpm(Math.min(el.clientWidth / (W + 1), el.clientHeight / (H + 1))))
    ro.observe(el)
    return () => ro.disconnect()
  }, [W, H])

  useEffect(() => setGotoTarget(null), [s.selected])

  const gotoBlocked = selected ? commandBlocked(selected, 'goto') : '로봇을 먼저 고르세요.'
  const iconR = Math.max(15 / ppm, 0.35)

  function onClick(e: MouseEvent<SVGSVGElement>) {
    if (!canCommand || !selected || gotoBlocked) return
    const svg = svgRef.current
    const ctm = svg?.getScreenCTM()
    if (!svg || !ctm) return
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse())
    const x = Math.round(pt.x * 10) / 10
    const y = Math.round(Y(pt.y) * 10) / 10
    if (x < 0.5 || x > W - 0.5 || y < 0.5 || y > H - 0.5) return
    setTarget([x, y])
  }

  function onKey(e: KeyboardEvent, id: string) {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      live.select(id)
    }
  }

  const summary = s.robots
    .map((r) => {
      const p = poses.get(r.id)
      return `${r.name} ${r.mode ? MODE_KO[r.mode] : '연결 기다리는 중'}${p ? ', ' + where(map, p) : ''}${r.battery ? `, 배터리 ${r.battery.percent.toFixed(0)}%` : ''}`
    })
    .join('. ')

  return (
    <div className="map-wrap">
      <svg
        ref={svgRef}
        className="map"
        viewBox={`-0.5 -0.5 ${W + 1} ${H + 1}`}
        preserveAspectRatio="xMidYMid meet"
        onClick={onClick}
        role="group"
        aria-label={`창고 지도 ${W} m × ${H} m`}
        style={{ cursor: canCommand && selected && !gotoBlocked ? 'crosshair' : 'default' }}
      >
        <desc>{summary}</desc>
        <g stroke="var(--rule)" strokeWidth={1} vectorEffect="non-scaling-stroke">
          {Array.from({ length: W + 1 }, (_, i) => (
            <line key={`v${i}`} x1={i} y1={0} x2={i} y2={H} vectorEffect="non-scaling-stroke" />
          ))}
          {Array.from({ length: H + 1 }, (_, i) => (
            <line key={`h${i}`} x1={0} y1={i} x2={W} y2={i} vectorEffect="non-scaling-stroke" />
          ))}
        </g>
        <rect x={0} y={0} width={W} height={H} fill="none" stroke="var(--ink-muted)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        {map.docks.map((d) => (
          <g key={d.slot}>
            <rect x={d.x - 0.6} y={Y(d.y) - 0.6} width={1.2} height={1.2} fill="var(--sheet)" stroke="var(--ink)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
            <text x={d.x + 0.9} y={Y(d.y) + 0.2} fontSize={Math.max(13 / ppm, 0.4)} fill="var(--ink-muted)">충전소 {d.slot}</text>
          </g>
        ))}
        {map.robots.map((r) => (
          <polygon
            key={r.id}
            points={r.patrol.map(([x, y]) => `${x},${Y(y)}`).join(' ')}
            fill="none"
            stroke="var(--ink-muted)"
            strokeWidth={1}
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {[...s.trails.entries()].map(([id, pts]) => (
          <polyline
            key={id}
            points={pts.map(([, x, y]) => `${x},${Y(y)}`).join(' ')}
            fill="none"
            stroke="var(--ink-muted)"
            strokeWidth={1.5}
            strokeDasharray="2 4"
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {target && (
          <path
            d={`M${target[0]},${Y(target[1]) - iconR} l${iconR},${iconR} l${-iconR},${iconR} l${-iconR},${-iconR}z`}
            fill="none"
            stroke="var(--signal)"
            strokeWidth={2}
            vectorEffect="non-scaling-stroke"
          />
        )}
        {s.robots.map((r) => {
          const p = poses.get(r.id)
          if (!p) return null
          return <RobotIcon key={r.id} robot={r} pose={p} r={iconR} Y={Y} selected={r.id === s.selected} onKey={onKey} />
        })}
      </svg>
    </div>
  )
}

function RobotIcon({
  robot,
  pose,
  r,
  Y,
  selected,
  onKey,
}: {
  robot: RobotSummary
  pose: Pose
  r: number
  Y: (y: number) => number
  selected: boolean
  onKey: (e: KeyboardEvent, id: string) => void
}) {
  const [icon, tone] = statusLook(robot)
  const deg = (-pose.yaw * 180) / Math.PI
  const alertColor = tone === 'caution' ? 'var(--caution)' : tone === 'danger' || tone === 'fallen' ? 'var(--danger)' : null
  const showAlert = robot.alert && robot.alert !== 'warming_up'
  return (
    <g
      className="robot"
      transform={`translate(${pose.x},${Y(pose.y)})`}
      tabIndex={0}
      role="button"
      aria-pressed={selected}
      aria-label={`${robot.name} 선택`}
      onClick={(e) => {
        e.stopPropagation()
        live.select(robot.id)
      }}
      onKeyDown={(e) => onKey(e, robot.id)}
      opacity={robot.connected ? 1 : 0.55}
    >
      <circle className="focus-ring" r={r * 1.8} fill="none" stroke="var(--signal)" strokeWidth={2} strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
      {selected && <circle r={r * 1.45} fill="none" stroke="var(--signal)" strokeWidth={2} vectorEffect="non-scaling-stroke" />}
      <g transform={`rotate(${deg})`}>
        <path d={`M${r},0 L${-r * 0.8},${r * 0.75} L${-r * 0.8},${-r * 0.75} Z`} fill="var(--ink)" />
      </g>
      <text x={0} y={r * 0.38} textAnchor="middle" fontSize={r * 1.0} fontWeight={600} fill="var(--sheet)" style={{ pointerEvents: 'none' }}>
        {robot.letter}
      </text>
      {showAlert && alertColor && (
        <g transform={`translate(${r * 1.1},${-r * 2.1}) scale(${(r * 1.2) / 16})`} color={alertColor}>
          <rect x={-1} y={-1} width={18} height={18} fill="var(--sheet)" />
          <StatusIcon kind={icon} size={16} />
        </g>
      )}
    </g>
  )
}

/** 목적지 지정: 지도 클릭 또는 x, y 입력 (DESIGN 6 지도, 9 접근성). 선택한 로봇 패널에 둔다. */
export function GotoBar({ robot, map }: { robot: RobotSummary; map: MapInfo }) {
  const target = useGotoTarget()
  const setTarget = setGotoTarget
  const blocked = commandBlocked(robot, 'goto')
  const { send, last, error } = useCommands(robot.id)
  const status = commandStatusText(robot.name, last?.action === 'goto' ? last : undefined, error)
  const [x, setX] = useState('')
  const [y, setY] = useState('')
  useEffect(() => {
    if (target) {
      setX(String(target[0]))
      setY(String(target[1]))
    }
  }, [target])
  const nx = Number(x)
  const ny = Number(y)
  const valid = x !== '' && y !== '' && nx >= 0.5 && nx <= map.width - 0.5 && ny >= 0.5 && ny <= map.height - 0.5
  return (
    <form
      className="map-confirm"
      onSubmit={(e) => {
        e.preventDefault()
        if (!valid || blocked) return
        void send('goto', [nx, ny])
        setTarget(null)
      }}
    >
      <span className="small muted">{blocked ? `목적지 지정 불가: ${blocked}` : '지도를 클릭하면 목적지를 지정합니다. 좌표로도 입력할 수 있습니다.'}</span>
      <label className="small">
        x (m) <input className="xy num" inputMode="decimal" value={x} onChange={(e) => setX(e.target.value)} disabled={!!blocked} />
      </label>
      <label className="small">
        y (m) <input className="xy num" inputMode="decimal" value={y} onChange={(e) => setY(e.target.value)} disabled={!!blocked} />
      </label>
      <button className="btn primary" type="submit" disabled={!valid || !!blocked}>
        {josa(robot.name, '을', '를')} 여기로 보내기
      </button>
      {target && (
        <button className="btn" type="button" onClick={() => setTarget(null)}>
          취소
        </button>
      )}
      <span className="cmd-status" role="status">{status}</span>
    </form>
  )
}
