// 로그인 토큰 저장과 만료 처리 (SPEC 9.1).
import type { Role } from './types'
import { DEMO } from './env'

const KEY = 'go1-control-auth'

export interface Session {
  token: string
  role: Role
  username: string
  expiresAt: number // epoch ms
}

export const DEMO_SESSION: Session = { token: 'demo', role: 'admin', username: '시연', expiresAt: Infinity }

export function loadSession(): Session | null {
  if (DEMO) return DEMO_SESSION
  try {
    const raw = sessionStorage.getItem(KEY)
    if (!raw) return null
    const s = JSON.parse(raw) as Session
    if (!s.token || s.expiresAt <= Date.now()) {
      sessionStorage.removeItem(KEY)
      return null
    }
    return s
  } catch {
    return null
  }
}

export function saveSession(s: Session): void {
  sessionStorage.setItem(KEY, JSON.stringify(s))
}

export function clearSession(): void {
  sessionStorage.removeItem(KEY)
}

/** 만료나 401로 로그아웃될 때 로그인 화면에 남길 문장. */
export const EXPIRED_NOTICE_KEY = 'go1-control-notice'
