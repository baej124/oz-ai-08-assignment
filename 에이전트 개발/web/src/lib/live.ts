// 실시간 상태 저장소. 실제 WebSocket 또는 시연 녹화 재생에서 메시지를 받는다 (SPEC 9.4).
import { useSyncExternalStore } from 'react'
import { api, demoLogs, expire, sendCommand } from './api'
import { loadSession } from './auth'
import { DEMO, DEMO_BASE } from './env'
import type { Action, CommandInfo, DetailMsg, LogEntry, RobotSummary, ServerMsg } from './types'

export const FOOTFALL_S = 10
const TRAIL_S = 60
const LOG_KEEP = 200
const RECONNECT = [1000, 2000, 4000, 8000]

export interface Frame { t: number; contact: number[]; tau: number[] }
export interface AiPoint { t: number; score: number; thr: number; fall: number; fallThr: number; event: boolean }

export interface LiveState {
  connection: 'connecting' | 'open' | 'closed'
  robots: RobotSummary[]
  prevRobots: Map<string, RobotSummary>
  fleetAt: number // performance.now() when robots arrived
  prevFleetAt: number
  logs: LogEntry[]
  commands: Map<string, CommandInfo>
  selected: string | null
  detail: DetailMsg | null
  frames: Frame[]
  ai: AiPoint[]
  trails: Map<string, [number, number, number][]>
  delays: number[]
  version: number
}

type Listener = () => void

class LiveStore {
  state: LiveState = {
    connection: 'connecting',
    robots: [],
    prevRobots: new Map(),
    fleetAt: 0,
    prevFleetAt: 0,
    logs: [],
    commands: new Map(),
    selected: null,
    detail: null,
    frames: [],
    ai: [],
    trails: new Map(),
    delays: [],
    version: 0,
  }
  private listeners = new Set<Listener>()
  private source: Source | null = null
  private pendingNotify = false

  subscribe = (l: Listener): (() => void) => {
    this.listeners.add(l)
    return () => this.listeners.delete(l)
  }

  getState = (): LiveState => this.state

  private notify(): void {
    if (this.pendingNotify) return
    this.pendingNotify = true
    requestAnimationFrame(() => {
      this.pendingNotify = false
      this.state = { ...this.state, version: this.state.version + 1 }
      this.listeners.forEach((l) => l())
    })
  }

  start(): void {
    if (this.source) return
    this.source = DEMO ? new DemoSource(this) : new WsSource(this)
    this.source.start()
  }

  stop(): void {
    this.source?.stop()
    this.source = null
  }

  select(id: string | null): void {
    if (this.state.selected === id) return
    this.state.selected = id
    this.state.detail = null
    this.state.frames = []
    this.state.ai = []
    this.source?.subscribeRobot(id)
    this.notify()
  }

  setConnection(c: LiveState['connection']): void {
    this.state.connection = c
    this.notify()
  }

  setLogs(logs: LogEntry[]): void {
    this.state.logs = logs.slice(0, LOG_KEEP)
    this.notify()
  }

  clearTrails(): void {
    this.state.trails = new Map()
  }

  /** 서버 메시지 하나를 반영한다. */
  handle(m: ServerMsg): void {
    const s = this.state
    switch (m.type) {
      case 'fleet': {
        s.prevRobots = new Map(s.robots.map((r) => [r.id, r]))
        s.prevFleetAt = s.fleetAt
        s.robots = m.robots
        s.fleetAt = performance.now()
        const now = Date.now()
        for (const r of m.robots) {
          if (!r.pose || !r.connected) continue
          const tr = s.trails.get(r.id) ?? []
          tr.push([now, r.pose.x, r.pose.y])
          while (tr.length && tr[0][0] < now - TRAIL_S * 1000) tr.shift()
          s.trails.set(r.id, tr)
        }
        if (s.selected === null && m.robots.length) this.select(m.robots[0].id)
        break
      }
      case 'detail': {
        if (m.robot_id !== s.selected) return
        s.delays.push(Date.now() - m.received_ms)
        if (s.delays.length > 600) s.delays.shift()
        s.detail = m
        for (let i = 0; i < m.samples.t.length; i++) {
          s.frames.push({ t: m.samples.t[i], contact: m.samples.contact[i], tau: m.samples.tau[i] })
        }
        const tEnd = m.t
        // 시연 초기화로 시각이 되돌아가면 기록을 비운다.
        if (s.frames.length > 1 && s.frames[0].t > tEnd) s.frames = s.frames.slice(-m.samples.t.length)
        s.frames = s.frames.filter((f) => f.t > tEnd - FOOTFALL_S)
        if (m.ai) {
          s.ai.push({
            t: m.t,
            score: m.ai.anomaly_score,
            thr: m.ai.anomaly_threshold,
            fall: m.ai.fall_prob,
            fallThr: m.ai.fall_threshold,
            event: m.event !== null,
          })
        }
        if (s.ai.length && s.ai[0].t > tEnd) s.ai = []
        s.ai = s.ai.filter((a) => a.t > tEnd - FOOTFALL_S)
        break
      }
      case 'log':
        s.logs = [m.log, ...s.logs].slice(0, LOG_KEEP)
        break
      case 'command_update':
        s.commands = new Map(s.commands).set(m.command.id, m.command)
        break
      case 'error':
        if (m.code === 'token_expired') expire('로그인이 만료됐습니다. 다시 로그인해 주세요.')
        else if (m.code === 'unauthorized') expire('로그인이 필요합니다.')
        return
      default:
        return
    }
    this.notify()
  }

  async command(robotId: string, action: Action, target?: [number, number]): Promise<CommandInfo> {
    if (!this.source) throw new Error('연결이 없습니다')
    const c = await this.source.command(robotId, action, target)
    this.handle({ type: 'command_update', command: c })
    return c
  }
}

interface Source {
  start(): void
  stop(): void
  subscribeRobot(id: string | null): void
  command(robotId: string, action: Action, target?: [number, number]): Promise<CommandInfo>
}

/** 실제 대시보드 WebSocket. 끊기면 1, 2, 4, 8초 간격으로 다시 연결한다. */
class WsSource implements Source {
  private ws: WebSocket | null = null
  private attempt = 0
  private stopped = false
  private timer: number | undefined
  private store: LiveStore
  constructor(store: LiveStore) {
    this.store = store
  }

  start(): void {
    this.stopped = false
    this.connect()
  }

  stop(): void {
    this.stopped = true
    window.clearTimeout(this.timer)
    this.ws?.close()
  }

  private connect(): void {
    const session = loadSession()
    if (!session) return
    this.store.setConnection('connecting')
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}/ws/dashboard`)
    this.ws = ws
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: session.token }))
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data) as ServerMsg
      if (m.type === 'hello') {
        this.attempt = 0
        this.store.setConnection('open')
        this.subscribeRobot(this.store.state.selected)
        void this.reload()
        return
      }
      this.store.handle(m)
    }
    ws.onclose = () => {
      if (this.stopped) return
      this.store.setConnection('closed')
      const delay = RECONNECT[Math.min(this.attempt, RECONNECT.length - 1)]
      this.attempt += 1
      this.timer = window.setTimeout(() => this.connect(), delay)
    }
  }

  /** 다시 연결되면 목록과 최근 로그를 REST로 다시 받는다 (SPEC 9.4). */
  private async reload(): Promise<void> {
    try {
      const [logs, robots] = await Promise.all([
        api<{ items: LogEntry[] }>('/api/logs?limit=50'),
        api<{ robots: RobotSummary[] }>('/api/robots'),
      ])
      this.store.setLogs(logs.items)
      this.store.handle({ type: 'fleet', server_ms: Date.now(), robots: robots.robots })
    } catch {
      /* 다음 연결 때 다시 시도한다 */
    }
  }

  subscribeRobot(id: string | null): void {
    if (this.ws?.readyState === WebSocket.OPEN && id) {
      this.ws.send(JSON.stringify({ type: 'subscribe', robot_id: id }))
    }
  }

  async command(robotId: string, action: Action, target?: [number, number]): Promise<CommandInfo> {
    return sendCommand(robotId, action, target)
  }
}

type Recorded = ServerMsg & { _t: number }

/** 시연 모드: 녹화한 메시지를 시각에 맞춰 반복 재생한다. 명령은 흉내만 낸다. */
class DemoSource implements Source {
  private messages: Recorded[] = []
  private index = 0
  private startedAt = 0
  private timer: number | undefined
  private subscribed: string | null = null
  private logSeq = 0
  private store: LiveStore
  constructor(store: LiveStore) {
    this.store = store
  }

  start(): void {
    void this.load()
  }

  private async load(): Promise<void> {
    try {
      const res = await fetch(`${DEMO_BASE}/record.jsonl`)
      const text = await res.text()
      this.messages = text
        .split('\n')
        .filter(Boolean)
        .map((l) => JSON.parse(l) as Recorded)
      this.store.setConnection('open')
      this.restart(false)
      this.timer = window.setInterval(() => this.tick(), 50)
    } catch {
      this.store.setConnection('closed')
    }
  }

  private restart(announce: boolean): void {
    this.index = 0
    this.startedAt = performance.now()
    this.store.clearTrails()
    if (announce) this.pushLog(null, 'system', 'info', '녹화를 처음부터 다시 재생합니다')
  }

  private pushLog(robotId: string | null, kind: string, level: LogEntry['level'], message: string, data: LogEntry['data'] = null): void {
    const log: LogEntry = {
      id: ++this.logSeq,
      robot_id: robotId,
      kind,
      level,
      message,
      data,
      created_at: new Date().toISOString(),
    }
    demoLogs.unshift(log)
    if (demoLogs.length > 1000) demoLogs.pop()
    this.store.handle({ type: 'log', log })
  }

  private tick(): void {
    const elapsed = (performance.now() - this.startedAt) / 1000
    const now = Date.now()
    while (this.index < this.messages.length && this.messages[this.index]._t <= elapsed) {
      const m = this.messages[this.index++]
      if (m.type === 'detail') {
        if (m.robot_id !== this.subscribed) continue
        this.store.handle({ ...m, received_ms: now })
      } else if (m.type === 'fleet') {
        this.store.handle({ ...m, robots: m.robots.map((r) => ({ ...r, received_ms: now })) })
      } else if (m.type === 'log') {
        this.pushLog(m.log.robot_id, m.log.kind, m.log.level, m.log.message, m.log.data)
      } else if (m.type === 'command_update') {
        this.store.handle(m)
      }
    }
    if (this.index >= this.messages.length && this.messages.length) this.restart(true)
  }

  stop(): void {
    window.clearInterval(this.timer)
  }

  subscribeRobot(id: string | null): void {
    this.subscribed = id
  }

  async command(robotId: string, action: Action, target?: [number, number]): Promise<CommandInfo> {
    return {
      id: `demo-${Date.now()}`,
      robot_id: robotId,
      username: '시연',
      action,
      target: target ?? null,
      status: 'demo',
      reason: null,
      created_at: new Date().toISOString(),
    }
  }
}

export const live = new LiveStore()

export function useLive(): LiveState {
  return useSyncExternalStore(live.subscribe, live.getState)
}

/** 선택한 로봇의 최신 요약. */
export function useSelected(): RobotSummary | null {
  const s = useLive()
  return s.robots.find((r) => r.id === s.selected) ?? null
}
