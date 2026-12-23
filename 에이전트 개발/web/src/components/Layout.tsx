// 머리글, 시연 모드 안내, 요약 줄 (DESIGN 5.2, 5.6).
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { clearSession, type Session } from '../lib/auth'
import { DEMO } from '../lib/env'
import { clock } from '../lib/ko'
import { live, useLive } from '../lib/live'
import { StatusIcon } from './Status'

export function Layout({ session, children }: { session: Session; children: ReactNode }) {
  const nav = useNavigate()
  const s = useLive()
  useEffect(() => {
    live.start()
  }, [])
  return (
    <div className="app">
      <header className="header">
        <span className="brand">보행 관제실</span>
        <nav className="nav" aria-label="메뉴">
          <NavLink to="/" end>관제</NavLink>
          <NavLink to="/logs">작업 로그</NavLink>
          <NavLink to="/model">모델 성능</NavLink>
        </nav>
        <span className="who small">
          {session.role === 'admin' ? '관리자' : '조회자'} {session.username}
          {!DEMO && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                live.stop()
                clearSession()
                nav('/login')
              }}
            >
              로그아웃
            </button>
          )}
        </span>
      </header>
      {DEMO && (
        <p className="banner" role="note">
          시연 모드: 미리 녹화한 관제 기록을 재생합니다. 명령은 실제 로봇에 전달되지 않습니다.
        </p>
      )}
      {s.connection === 'closed' && (
        <p className="notice" role="alert">서버와 연결이 끊겼습니다. 다시 연결하는 중입니다.</p>
      )}
      {children}
    </div>
  )
}

export function SummaryBar() {
  const s = useLive()
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(id)
  }, [])
  const count = (f: (a: Record<string, boolean>) => boolean) => s.robots.filter((r) => f(r.alerts)).length
  const anomaly = count((a) => a.anomaly || a.fall_risk || a.fallen)
  const battery = count((a) => a.battery_low)
  const offline = count((a) => a.offline)
  return (
    <div className="summary small" aria-label="요약">
      <span className="item">로봇 {s.robots.length}대</span>
      <span className="item" style={{ color: anomaly ? 'var(--caution)' : undefined }}>
        <StatusIcon kind="triangle" size={12} /> 이상 <span className="num">{anomaly}</span>
      </span>
      <span className="item" style={{ color: battery ? 'var(--caution)' : undefined }}>
        <StatusIcon kind="vbar" size={12} /> 배터리 부족 <span className="num">{battery}</span>
      </span>
      <span className="item" style={{ color: offline ? 'var(--danger)' : undefined }}>
        <StatusIcon kind="cross" size={12} /> 연결 끊김 <span className="num">{offline}</span>
      </span>
      <span className="item clock num">{clock(now)}</span>
    </div>
  )
}
