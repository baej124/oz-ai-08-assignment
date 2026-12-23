// REST 호출. 시연 모드에서는 녹화와 함께 저장한 응답을 돌려준다.
import { clearSession, EXPIRED_NOTICE_KEY, loadSession } from './auth'
import { DEMO, DEMO_BASE } from './env'
import type { Action, CommandInfo, LogEntry } from './types'

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

let demoRest: Promise<Record<string, unknown>> | null = null
function demoData(): Promise<Record<string, unknown>> {
  demoRest ??= fetch(`${DEMO_BASE}/rest.json`).then((r) => r.json())
  return demoRest
}

/** 시연 모드에서 쌓인 로그 (live.ts가 채운다). */
export const demoLogs: LogEntry[] = []

async function demoGet<T>(path: string): Promise<T> {
  const d = await demoData()
  const url = new URL(path, 'http://x')
  const p = url.pathname
  if (p === '/api/logs') {
    const q = url.searchParams
    const kinds = q.get('kind')?.split(',')
    const levels = q.get('level')?.split(',')
    const rid = q.get('robot_id')
    const since = q.get('since')
    const items = demoLogs.filter(
      (l) =>
        (!rid || l.robot_id === rid) &&
        (!kinds || kinds.includes(l.kind)) &&
        (!levels || levels.includes(l.level)) &&
        (!since || l.created_at >= since),
    )
    const limit = Number(q.get('limit') ?? 50)
    const cursor = Number(q.get('cursor') ?? 0)
    const start = cursor ? items.findIndex((l) => Number(l.id) < cursor) : 0
    const page = start < 0 ? [] : items.slice(start, start + limit)
    const more = start >= 0 && start + limit < items.length
    return { items: page, next_cursor: more ? page[page.length - 1].id : null } as T
  }
  if (p === '/api/anomalies') {
    const all = (d.anomalies as { items: { robot_id: string }[] }).items
    const rid = url.searchParams.get('robot_id')
    return { items: all.filter((a) => !rid || a.robot_id === rid) } as T
  }
  const m = p.match(/^\/api\/anomalies\/(\d+)$/)
  if (m) {
    const all = (d.anomalies as { items: { id: number }[] }).items
    const row = all.find((a) => a.id === Number(m[1]))
    if (!row) throw new ApiError(404, 'anomaly_not_found', '그런 이상 이벤트가 없습니다.')
    return row as T
  }
  if (p === '/api/map') return d.map as T
  if (p === '/api/metrics') return d.metrics as T
  if (p.match(/^\/api\/robots\/[^/]+\/trail$/)) return { points: [] } as T
  throw new ApiError(404, 'not_in_demo', '시연 모드에서는 볼 수 없는 정보입니다.')
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  if (DEMO) return demoGet<T>(path)
  const s = loadSession()
  const headers = new Headers(init?.headers)
  if (s) headers.set('Authorization', `Bearer ${s.token}`)
  if (init?.body) headers.set('Content-Type', 'application/json')
  let res: Response
  try {
    res = await fetch(path, { ...init, headers })
  } catch {
    throw new ApiError(0, 'network', '서버와 연결이 끊겼습니다. 다시 연결하는 중입니다.')
  }
  if (res.status === 401 && path !== '/api/auth/login') {
    const body = await res.json().catch(() => null)
    expire(body?.error?.code === 'token_expired' ? '로그인이 만료됐습니다. 다시 로그인해 주세요.' : '로그인이 필요합니다.')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new ApiError(res.status, body?.error?.code ?? 'http_error', body?.error?.message ?? `요청이 실패했습니다 (${res.status}).`)
  }
  return (await res.json()) as T
}

/** 로그아웃시키고 로그인 화면으로 보낸다. */
export function expire(notice: string): void {
  clearSession()
  sessionStorage.setItem(EXPIRED_NOTICE_KEY, notice)
  if (location.pathname !== '/login') location.assign('/login')
}

export function sendCommand(robotId: string, action: Action, target?: [number, number]): Promise<CommandInfo> {
  return api<CommandInfo>(`/api/robots/${robotId}/commands`, {
    method: 'POST',
    body: JSON.stringify({ action, target: target ?? null }),
  })
}
