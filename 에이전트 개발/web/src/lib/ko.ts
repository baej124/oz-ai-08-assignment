// 화면 문구 (DESIGN 7). 코드 이름은 화면에 내보내지 않는다.
import type { Action, Alert, Mode, RobotSummary } from './types'

export const MODE_KO: Record<Mode, string> = {
  idle: '대기',
  patrolling: '순찰 중',
  moving: '이동 중',
  returning: '귀환 중',
  charging: '충전 중',
  stopped: '정지',
  fallen: '넘어짐',
}

export const ACTION_KO: Record<Action, string> = {
  stop: '정지',
  resume: '재개',
  return_to_dock: '충전소로 귀환',
  goto: '목적지로 이동',
}

export const FAULT_KO: Record<string, string> = {
  normal: '정상',
  motor_weak: '모터 약화',
  joint_friction: '관절 마찰 증가',
  imu_bias: '자세 센서 오차',
  push: '외부 충격',
  unknown: '알 수 없는 이상',
}

export const LEG_KO: Record<string, string> = { FL: '앞왼쪽', FR: '앞오른쪽', RL: '뒤왼쪽', RR: '뒤오른쪽' }
export const PART_KO: Record<string, string> = { hip: '엉덩이', thigh: '허벅지', calf: '무릎' }
/** 화면의 다리 순서. 모든 구역에서 같다 (DESIGN 10). */
export const DISPLAY_LEGS = ['FL', 'FR', 'RL', 'RR'] as const
/** 시뮬레이터 관절 순서 (서버가 보내는 tau 배열 순서). */
export const SIM_JOINTS = [
  'FR_hip', 'FR_thigh', 'FR_calf', 'FL_hip', 'FL_thigh', 'FL_calf',
  'RR_hip', 'RR_thigh', 'RR_calf', 'RL_hip', 'RL_thigh', 'RL_calf',
]

/** 받침에 따라 조사를 붙인다: josa('무릎', '이', '가') → '무릎이'. */
export function josa(word: string, withFinal: string, withoutFinal: string): string {
  const code = word.charCodeAt(word.length - 1)
  if (code < 0xac00 || code > 0xd7a3) return `${word}${withoutFinal}`
  return `${word}${(code - 0xac00) % 28 ? withFinal : withoutFinal}`
}

export function jointKo(joint: string): string {
  const [leg, part] = joint.split('_')
  return `${LEG_KO[leg] ?? leg} ${PART_KO[part] ?? part}`
}

const GROUP_KO: Record<string, string> = {
  q_dev: '관절 각도',
  dq: '관절 속도',
  tau: '관절 토크',
  q_target_dev: '목표 관절 각도',
  gyro: '회전 속도',
  gravity: '기울기',
  command: '속도 명령',
}
const AXIS_KO: Record<string, string> = { x: '앞뒤축', y: '좌우축', z: '수직축', vx: '전진', vy: '옆걸음', wz: '회전' }

/** 모델 채널 이름(tau.FL_calf)을 우리말로. */
export function channelKo(ch: string): string {
  const [group, rest] = ch.split('.')
  const g = GROUP_KO[group] ?? group
  if (rest && rest.includes('_')) return `${jointKo(rest)} ${g}`
  return `${g} (${AXIS_KO[rest] ?? rest})`
}

export const REJECT_KO: Record<string, string> = {
  fallen: '넘어진 상태에서는 이동할 수 없습니다.',
  charging: '충전 중에는 받을 수 없는 명령입니다.',
  invalid_state: '지금 상태에서는 받을 수 없는 명령입니다.',
  out_of_bounds: '목적지가 지도 밖입니다.',
  bad_target: '목적지 형식이 맞지 않습니다.',
}

export const KIND_KO: Record<string, string> = {
  mode: '상태',
  command: '명령',
  battery: '배터리',
  anomaly: '이상',
  connection: '연결',
  system: '시스템',
}
export const LEVEL_KO: Record<string, string> = { info: '알림', warning: '주의', danger: '위험' }

export const ALERT_TITLE: Record<Alert, string> = {
  offline: '연결 끊김',
  fallen: '넘어짐',
  fall_risk: '낙상 위험',
  anomaly: '이상 감지',
  battery_low: '배터리 부족',
  warming_up: '센서 값을 모으는 중',
}

/** 상태 제목: 경고가 있으면 경고, 없으면 동작 상태. */
export function statusTitle(r: RobotSummary): string {
  if (r.alert) return ALERT_TITLE[r.alert]
  return r.mode ? MODE_KO[r.mode] : '연결 기다리는 중'
}

const CAUSE_BY_CLASS: Record<string, (j: string | null) => string> = {
  motor_weak: (j) => `${j ? jointKo(j) : '다리 관절'}의 힘이 평소보다 약할 가능성이 가장 높습니다.`,
  joint_friction: (j) => `${josa(j ? jointKo(j) : '다리 관절', '이', '가')} 평소보다 뻑뻑할 가능성이 가장 높습니다.`,
  imu_bias: () => '자세 센서 값이 실제 기울기와 다를 가능성이 가장 높습니다.',
  push: () => '외부 충격을 받았을 가능성이 가장 높습니다.',
  unknown: () => '평소와 다른 움직임입니다. 원인은 특정하지 못했습니다.',
}

/** 상태 제목 아래의 한 문장. */
export function statusCause(r: RobotSummary): string {
  switch (r.alert) {
    case 'offline':
      return `${r.name}의 데이터가 2초 넘게 오지 않습니다. 마지막 위치를 표시합니다.`
    case 'fallen':
      return '몸통이 기울어 넘어졌습니다. 현장 확인이 필요합니다.'
    case 'fall_risk':
      return `곧 넘어질 가능성이 높습니다 (낙상 확률 ${pct(r.ai?.fall_prob)}).`
    case 'anomaly': {
      const ev = r.event
      if (!ev || ev.fault_class === null) return '평소와 다른 움직임을 감지했습니다. 원인을 분석하는 중입니다.'
      return (CAUSE_BY_CLASS[ev.fault_class] ?? CAUSE_BY_CLASS.unknown)(ev.suspect_joint)
    }
    case 'battery_low':
      return '배터리가 20% 아래입니다. 10% 아래가 되면 스스로 충전소로 돌아갑니다.'
    case 'warming_up':
      return 'AI 판정에 필요한 1.3초 분량의 센서 값을 모으는 중입니다.'
    default:
      return taskText(r)
  }
}

export function taskText(r: RobotSummary): string {
  const t = r.task
  switch (r.mode) {
    case 'patrolling':
      return `순찰 경로의 ${(t?.waypoint ?? 0) + 1}번째 지점으로 가는 중입니다.`
    case 'moving':
      return t?.target ? `(${t.target[0].toFixed(1)}, ${t.target[1].toFixed(1)}) 위치로 가는 중입니다.` : '목적지로 가는 중입니다.'
    case 'returning':
      return `충전소 ${r.dock.slot}번 칸으로 돌아가는 중입니다.`
    case 'charging':
      return `충전소 ${r.dock.slot}번 칸에서 충전하고 있습니다.`
    case 'stopped':
      return '관리자가 정지시켰습니다. 재개 명령을 기다립니다.'
    case 'idle':
      return '할 일 없이 서 있습니다.'
    case 'fallen':
      return '넘어졌습니다.'
    default:
      return '아직 데이터가 오지 않았습니다.'
  }
}

/** 목록용 짧은 작업 설명. */
export function taskShort(r: RobotSummary): string {
  const t = r.task
  if (!t || !r.mode) return '-'
  if (t.kind === 'patrol') return `순찰 ${(t.waypoint ?? 0) + 1}번 지점`
  if (t.kind === 'goto' && t.target) return `(${t.target[0].toFixed(0)}, ${t.target[1].toFixed(0)})로 이동`
  if (t.kind === 'dock') return `충전소 ${r.dock.slot}번`
  return '-'
}

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '-'
  return `${(v * 100).toFixed(digits)}%`
}

export function minutesText(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return ''
  if (sec < 60) return '1분 미만'
  return `약 ${Math.round(sec / 60)}분`
}

/** SPEC 8.3: 지금 받을 수 없는 명령이면 그 이유, 받을 수 있으면 null. */
export function commandBlocked(r: RobotSummary, a: Action): string | null {
  if (!r.connected) return `${r.name}가 연결돼 있지 않습니다.`
  const m = r.mode
  if (m === 'fallen') return '넘어진 상태에서는 받을 수 없습니다.'
  if (a === 'resume' && m !== 'stopped' && m !== 'idle') return '정지나 대기 상태에서만 재개할 수 있습니다.'
  if ((a === 'return_to_dock' || a === 'goto') && m === 'charging') return '충전 중에는 받을 수 없습니다.'
  if (a === 'return_to_dock' && m === 'returning') return '이미 충전소로 돌아가는 중입니다.'
  if (a === 'stop' && m === 'stopped') return '이미 정지했습니다.'
  return null
}

export function clock(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

export function timeText(iso: string): string {
  return clock(new Date(iso))
}

export function dateTimeText(iso: string): string {
  const d = new Date(iso)
  return `${d.getMonth() + 1}/${d.getDate()} ${clock(d)}`
}
