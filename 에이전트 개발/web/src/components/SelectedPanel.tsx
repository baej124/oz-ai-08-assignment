// 관제 화면 아래쪽: 선택한 로봇 (DESIGN 5.2).
import { Link } from 'react-router-dom'
import { FOOTFALL_S, useLive, useSelected } from '../lib/live'
import { ScoreChart } from './AiCharts'
import { CommandButtons } from './Commands'
import { Footfall } from './Footfall'
import { GotoBar } from './MapView'
import { Facts, StatusSentence } from './StatusSentence'
import type { MapInfo } from '../lib/types'

const narrow = typeof window !== 'undefined' && window.matchMedia('(max-width: 639px)').matches

export function SelectedPanel({ canCommand, map }: { canCommand: boolean; map: MapInfo | null }) {
  const s = useLive()
  const robot = useSelected()
  if (!robot) return <section className="panel"><p className="muted">로봇을 고르면 자세한 상태가 여기에 나옵니다.</p></section>
  const seconds = narrow ? 5 : FOOTFALL_S
  const tEnd = s.frames.length ? s.frames[s.frames.length - 1].t : 0
  const frames = narrow ? s.frames.filter((f) => f.t > tEnd - 5) : s.frames
  const ai = narrow ? s.ai.filter((a) => a.t > tEnd - 5) : s.ai
  return (
    <section className="panel" aria-label={`선택한 로봇 ${robot.name}`}>
      <div className="panel-head">
        <h2 className="section-title grow">선택한 로봇: {robot.name}</h2>
        <Link to={`/robots/${robot.id}`}>상세 보기 →</Link>
      </div>
      <div className="sentence">
        <StatusSentence robot={robot} />
        <Facts robot={robot} />
      </div>
      {canCommand && <CommandButtons robot={robot} />}
      {canCommand && map && <GotoBar robot={robot} map={map} />}
      <div className="charts">
        <div>
          <div className="chart-label small muted"><span>발자국 기록 (최근 {seconds}초)</span><span>막대: 발이 땅에 닿은 구간</span></div>
          <Footfall frames={frames} ai={ai} seconds={seconds} />
        </div>
        <ScoreChart ai={ai} tEnd={tEnd} seconds={seconds} />
      </div>
    </section>
  )
}
