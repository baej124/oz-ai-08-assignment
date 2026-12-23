// 관제 화면 `/` (DESIGN 5.2).
import { KIND_KO, timeText } from '../lib/ko'
import { useLive } from '../lib/live'
import type { MapInfo } from '../lib/types'
import { useApi } from '../lib/useApi'
import { SummaryBar } from '../components/Layout'
import { MapView } from '../components/MapView'
import { RobotList } from '../components/RobotList'
import { SelectedPanel } from '../components/SelectedPanel'

export function Control({ canCommand }: { canCommand: boolean }) {
  const map = useApi<MapInfo>('/api/map')
  const s = useLive()
  return (
    <main>
      <SummaryBar />
      <div className="control">
        <section className="left" aria-label="창고 지도">
          <div className="legend small muted">
            <span className="section-title" style={{ color: 'var(--ink)' }}>
              창고 지도{map.data ? ` (${map.data.width} m × ${map.data.height} m)` : ''}
            </span>
            <span>─ 순찰 경로</span>
            <span>⋯ 최근 60초 자취</span>
            {canCommand && <span>◇ 목적지</span>}
          </div>
          {map.data ? <MapView map={map.data} canCommand={canCommand} /> : <p className="muted">{map.error ?? '지도를 불러오는 중입니다.'}</p>}
        </section>
        <aside className="right">
          <h2 className="section-title" style={{ padding: '12px 16px 4px' }}>로봇</h2>
          {s.robots.length ? <RobotList /> : <p className="muted" style={{ padding: '0 16px' }}>로봇 데이터를 기다리는 중입니다.</p>}
          <section className="recent" aria-label="최근 로그">
            <h2 className="section-title">최근 로그</h2>
            {s.logs.length === 0 ? (
              <p className="small muted">아직 기록이 없습니다.</p>
            ) : (
              <ol>
                {s.logs.slice(0, 30).map((l) => (
                  <li key={l.id} className={`lv-${l.level}`}>
                    <span className="num muted">{timeText(l.created_at)}</span>
                    <span>
                      <span className="sr-only">{KIND_KO[l.kind]} </span>
                      {l.message}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </aside>
      </div>
      <SelectedPanel canCommand={canCommand} map={map.data} />
    </main>
  )
}
