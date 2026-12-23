// 위에서 본 단순한 로봇 그림 (DESIGN 6). 의심 관절만 채우고 이름을 적는다.
import { jointKo } from '../lib/ko'

const LEGS: Record<string, { x: number; y: number; sx: number }> = {
  FL: { x: 60, y: 40, sx: -1 },
  FR: { x: 140, y: 40, sx: 1 },
  RL: { x: 60, y: 160, sx: -1 },
  RR: { x: 140, y: 160, sx: 1 },
}
const PARTS = ['hip', 'thigh', 'calf'] as const

export function RobotFigure({ suspect }: { suspect: string | null }) {
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox="0 0 200 210" width="100%" style={{ maxWidth: 260 }} role="img" aria-label={suspect ? `의심 관절: ${jointKo(suspect)}` : '의심 관절 없음'}>
        <text x={100} y={12} textAnchor="middle" fontSize={11} fill="var(--ink-muted)">앞</text>
        <rect x={60} y={30} width={80} height={140} fill="none" stroke="var(--ink)" strokeWidth={2} />
        {Object.entries(LEGS).map(([leg, p]) => {
          const pts = PARTS.map((_, i) => ({ x: p.x + p.sx * (8 + i * 18), y: p.y + i * 12 }))
          return (
            <g key={leg}>
              <polyline points={pts.map((q) => `${q.x},${q.y}`).join(' ')} fill="none" stroke="var(--ink)" strokeWidth={2} />
              {PARTS.map((part, i) => {
                const name = `${leg}_${part}`
                const on = name === suspect
                return <circle key={part} cx={pts[i].x} cy={pts[i].y} r={on ? 7 : 5} fill={on ? 'var(--caution)' : 'var(--sheet)'} stroke="var(--ink)" strokeWidth={1.5} />
              })}
            </g>
          )
        })}
      </svg>
      <figcaption>{suspect ? <strong>의심 관절: {jointKo(suspect)}</strong> : <span className="muted">의심 관절 없음</span>}</figcaption>
    </figure>
  )
}
