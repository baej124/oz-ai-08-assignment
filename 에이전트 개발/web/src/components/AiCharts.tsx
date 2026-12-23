// 이상 점수·낙상 위험 차트. 발자국 기록과 같은 시간축(최근 10초)을 쓴다.
import { useMemo } from 'react'
import type { AiPoint } from '../lib/live'
import { LineChart } from './LineChart'

export function ScoreChart({ ai, tEnd, seconds, height = 120 }: { ai: AiPoint[]; tEnd: number; seconds: number; height?: number }) {
  const data = useMemo(() => {
    const xs = ai.map((a) => a.t - tEnd)
    return [xs, ai.map((a) => a.score)]
  }, [ai, tEnd])
  const thr = ai.length ? ai[ai.length - 1].thr : 0
  const max = Math.max(thr * 3, ...ai.map((a) => a.score), 0.01)
  return (
    <LineChart
      data={data}
      series={[{ label: '이상 점수', color: 'var(--signal)' }]}
      thresholds={[{ value: thr, label: '기준선' }]}
      yLabel="이상 점수"
      xLabel={`시간 (초, 0 = 지금)`}
      yRange={[0, Math.ceil(max * 10) / 10]}
      xRange={[-seconds, 0]}
      height={height}
      ariaLabel={`최근 ${seconds}초 이상 점수. 지금 ${ai.length ? ai[ai.length - 1].score.toFixed(2) : '-'}, 기준선 ${thr.toFixed(2)}`}
    />
  )
}

export function FallChart({ ai, tEnd, seconds = 10, height = 110 }: { ai: AiPoint[]; tEnd: number; seconds?: number; height?: number }) {
  const data = useMemo(() => [ai.map((a) => a.t - tEnd), ai.map((a) => a.fall)], [ai, tEnd])
  const thr = ai.length ? ai[ai.length - 1].fallThr : 0.5
  return (
    <LineChart
      data={data}
      series={[{ label: '낙상 확률', color: 'var(--signal)' }]}
      thresholds={[{ value: thr, label: '낙상 위험 기준' }]}
      yLabel="낙상 확률"
      xLabel="시간 (초, 0 = 지금)"
      yRange={[0, 1]}
      xRange={[-seconds, 0]}
      height={height}
      ariaLabel={`낙상 확률. 지금 ${ai.length ? (ai[ai.length - 1].fall * 100).toFixed(0) : '-'}%`}
    />
  )
}
