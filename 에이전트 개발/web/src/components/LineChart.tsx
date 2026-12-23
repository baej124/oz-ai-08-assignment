// uPlot 선 차트 (DESIGN 6 차트). 선 1.5 px, 기준선은 점선에 이름을 직접 적는다.
import { useEffect, useRef } from 'react'
import uPlot from 'uplot'
import 'uplot/dist/uPlot.min.css'

export interface Series {
  label: string
  color: string
  dash?: number[]
  width?: number
}

export interface Threshold {
  value: number
  label: string
}

/** Canvas는 CSS 변수를 모르므로 var(--x)를 실제 색으로 바꾼다. */
function resolveColor(c: string): string {
  const m = c.match(/^var\((--[\w-]+)\)$/)
  return m ? getComputedStyle(document.documentElement).getPropertyValue(m[1]).trim() : c
}

export function LineChart({
  data,
  series,
  height = 120,
  yLabel,
  xLabel = '시간 (초)',
  yRange,
  xRange,
  thresholds = [],
  ariaLabel,
}: {
  data: number[][]
  series: Series[]
  height?: number
  yLabel: string
  xLabel?: string
  yRange?: [number, number]
  xRange?: [number, number]
  thresholds?: Threshold[]
  ariaLabel: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const plot = useRef<uPlot | null>(null)
  const thrRef = useRef(thresholds)
  thrRef.current = thresholds

  useEffect(() => {
    const el = box.current
    if (!el) return
    const style = getComputedStyle(document.documentElement)
    const muted = style.getPropertyValue('--ink-muted').trim()
    const rule = style.getPropertyValue('--rule').trim()
    const font = `13px ${getComputedStyle(el).fontFamily}`
    const opts: uPlot.Options = {
      width: el.clientWidth,
      height,
      legend: { show: false },
      cursor: { show: false },
      scales: {
        x: xRange ? { time: false, range: xRange } : { time: false },
        y: yRange ? { range: yRange } : { auto: true },
      },
      axes: [
        { stroke: muted, font, grid: { stroke: rule, width: 1 }, ticks: { stroke: rule }, label: xLabel, labelFont: font, labelSize: 18, size: 36 },
        { stroke: muted, font, grid: { stroke: rule, width: 1 }, ticks: { stroke: rule }, label: yLabel, labelFont: font, labelSize: 18, size: 52, space: 20 },
      ],
      series: [{}, ...series.map((s) => ({ label: s.label, stroke: resolveColor(s.color), width: s.width ?? 1.5, dash: s.dash, points: { show: false } }))],
      hooks: {
        draw: [
          (u) => {
            const ctx = u.ctx
            ctx.save()
            ctx.strokeStyle = muted
            ctx.fillStyle = muted
            ctx.setLineDash([4, 4])
            ctx.lineWidth = 1 * devicePixelRatio
            ctx.font = `${13 * devicePixelRatio}px ${getComputedStyle(el).fontFamily}`
            for (const t of thrRef.current) {
              const y = u.valToPos(t.value, 'y', true)
              if (!Number.isFinite(y) || y < u.bbox.top || y > u.bbox.top + u.bbox.height) continue
              ctx.beginPath()
              ctx.moveTo(u.bbox.left, y)
              ctx.lineTo(u.bbox.left + u.bbox.width, y)
              ctx.stroke()
              ctx.textAlign = 'right'
              const below = y - u.bbox.top < 16 * devicePixelRatio
              ctx.fillText(t.label, u.bbox.left + u.bbox.width - 4 * devicePixelRatio, below ? y + 14 * devicePixelRatio : y - 4 * devicePixelRatio)
            }
            ctx.restore()
          },
        ],
      },
    }
    plot.current = new uPlot(opts, data as uPlot.AlignedData, el)
    const ro = new ResizeObserver(() => plot.current?.setSize({ width: el.clientWidth, height }))
    ro.observe(el)
    return () => {
      ro.disconnect()
      plot.current?.destroy()
      plot.current = null
    }
    // 차트 모양이 바뀔 때만 다시 만든다. 데이터는 아래에서 갱신한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [height, yLabel, xLabel, series.length, yRange?.[0], yRange?.[1], xRange?.[0], xRange?.[1]])

  useEffect(() => {
    plot.current?.setData(data as uPlot.AlignedData)
  }, [data])

  return <div ref={box} role="img" aria-label={ariaLabel} />
}
