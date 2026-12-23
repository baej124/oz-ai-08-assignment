// 발자국 기록 (DESIGN 6). Canvas. 오른쪽 끝이 현재, 발이 닿은 구간만 막대로 그린다.
import { useEffect, useRef } from 'react'
import { DISPLAY_LEGS, LEG_KO } from '../lib/ko'
import type { AiPoint, Frame } from '../lib/live'

const ROW = 14
const GAP = 8
const LABEL_W = 64

function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim()
}

export function Footfall({ frames, ai, seconds }: { frames: Frame[]; ai: AiPoint[]; seconds: number }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current
    if (!cv) return
    const dpr = window.devicePixelRatio || 1
    const w = cv.clientWidth
    const h = DISPLAY_LEGS.length * (ROW + GAP)
    cv.width = Math.round(w * dpr)
    cv.height = Math.round(h * dpr)
    const g = cv.getContext('2d')
    if (!g) return
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    g.clearRect(0, 0, w, h)
    const tEnd = frames.length ? frames[frames.length - 1].t : 0
    const t0 = tEnd - seconds
    const plotW = w - LABEL_W
    const X = (t: number) => LABEL_W + ((t - t0) / seconds) * plotW
    // 이상 구간 배경 (네 줄 전체)
    for (let i = 0; i < ai.length; i++) {
      const a = ai[i]
      const tone = a.fall > a.fallThr ? css('--danger-tint') : a.score > a.thr ? css('--caution-tint') : ''
      if (!tone) continue
      g.fillStyle = tone
      const x0 = X(a.t - 0.1)
      g.fillRect(Math.max(LABEL_W, x0), 0, X(a.t) - Math.max(LABEL_W, x0) + 0.5, h)
    }
    g.font = `13px ${getComputedStyle(cv).fontFamily}`
    g.textBaseline = 'middle'
    DISPLAY_LEGS.forEach((leg, row) => {
      const y = row * (ROW + GAP) + GAP / 2
      g.fillStyle = css('--ink-muted')
      g.fillText(LEG_KO[leg], 0, y + ROW / 2)
      g.fillStyle = css('--ink')
      let start: number | null = null
      for (let i = 0; i < frames.length; i++) {
        const on = frames[i].contact[row] > 0
        if (on && start === null) start = frames[i].t
        const end = !on || i === frames.length - 1
        if (start !== null && end) {
          const tE = on ? frames[i].t : frames[i].t
          const x0 = Math.max(LABEL_W, X(start))
          g.fillRect(x0, y, Math.max(1, X(tE) - x0), ROW)
          start = null
        }
      }
    })
  }, [frames, ai, seconds])
  const steps = DISPLAY_LEGS.map((leg, row) => {
    let n = 0
    for (let i = 1; i < frames.length; i++) if (frames[i].contact[row] > 0 && frames[i - 1].contact[row] === 0) n++
    return `${LEG_KO[leg]} ${n}걸음`
  })
  return (
    <figure style={{ margin: 0 }}>
      <canvas ref={ref} className="footfall" style={{ height: DISPLAY_LEGS.length * (ROW + GAP) }} aria-hidden />
      <figcaption className="sr-only">
        최근 {seconds}초 발자국: {steps.join(', ')}.
      </figcaption>
    </figure>
  )
}
