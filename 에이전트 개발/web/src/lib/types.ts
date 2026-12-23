// 서버 메시지 형식 (SPEC 9). api/services/hub.py와 맞춘다.

export type Mode = 'idle' | 'patrolling' | 'moving' | 'returning' | 'charging' | 'stopped' | 'fallen'
export type Alert = 'offline' | 'fallen' | 'fall_risk' | 'anomaly' | 'battery_low' | 'warming_up'
export type Action = 'stop' | 'resume' | 'return_to_dock' | 'goto'
export type Role = 'admin' | 'viewer'

export interface Pose { x: number; y: number; yaw: number }

export interface EventBrief {
  id: number | null
  opened_t: number
  fault_class: string | null
  fault_confidence: number | null
  suspect_joint: string | null
  fault_probs: Record<string, number>
}

export interface RobotSummary {
  id: string
  name: string
  letter: string
  dock: { slot: number; x: number; y: number }
  connected: boolean
  last_seen_s: number | null
  t: number | null
  pose: Pose | null
  velocity: { vx: number; wz: number } | null
  mode: Mode | null
  task: { kind: 'patrol' | 'goto' | 'dock' | 'none'; waypoint: number | null; target: [number, number] | null } | null
  battery: { percent: number; power_w: number; time_left_s: number | null } | null
  alert: Alert | null
  alerts: Record<Alert, boolean>
  ai: { anomaly_score: number; fall_prob: number } | null
  event: EventBrief | null
  received_ms: number
}

export interface AIResult {
  anomaly_score: number
  anomaly_threshold: number
  fault_probs: Record<string, number>
  joint_probs: Record<string, number>
  fall_prob: number
  fall_threshold: number
  latency_ms: number
}

export interface FleetMsg { type: 'fleet'; server_ms: number; robots: RobotSummary[] }
export interface DetailMsg {
  type: 'detail'
  robot_id: string
  t: number
  received_ms: number
  samples: { t: number[]; contact: number[][]; tau: number[][] }
  ai: AIResult | null
  ready: boolean
  event: EventBrief | null
}
export interface LogEntry {
  id: number | string
  robot_id: string | null
  kind: string
  level: 'info' | 'warning' | 'danger'
  message: string
  data: Record<string, unknown> | null
  created_at: string
}
export interface LogMsg { type: 'log'; log: LogEntry }
export interface CommandInfo {
  id: string
  robot_id: string
  username: string | null
  action: Action
  target: [number, number] | null
  status: 'pending' | 'accepted' | 'rejected' | 'completed' | 'timeout' | 'demo'
  reason: string | null
  created_at: string
}
export interface CommandMsg { type: 'command_update'; command: CommandInfo }
export type ServerMsg =
  | FleetMsg
  | DetailMsg
  | LogMsg
  | CommandMsg
  | { type: 'hello'; username: string; role: Role }
  | { type: 'error'; code: string }

export interface MapInfo {
  width: number
  height: number
  docks: { slot: number; x: number; y: number }[]
  robots: { id: string; name: string; letter: string; dock_slot: number; patrol: [number, number][] }[]
}

export interface Anomaly {
  id: number
  robot_id: string
  opened_at: string
  closed_at: string | null
  peak_anomaly: number
  peak_fall_prob: number
  fault_class: string | null
  fault_confidence: number | null
  suspect_joint: string | null
  evidence: {
    fault_probs?: Record<string, number>
    top_channels?: { channel: string; error: number }[]
    joint_probs?: Record<string, number>
  } | null
  fell: boolean
}
