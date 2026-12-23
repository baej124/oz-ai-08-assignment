// 명령 보내기와 상태 표시 (DESIGN 6 버튼: 보내는 중 → 수락됨 / 거절됨: 사유 / 응답 없음).
import { useState } from 'react'
import { ApiError } from './api'
import { REJECT_KO } from './ko'
import { live, useLive } from './live'
import type { Action, CommandInfo } from './types'

const lastByRobot = new Map<string, string>()
const errorByRobot = new Map<string, string>()

export function useCommands(robotId: string | null) {
  const s = useLive()
  const [, force] = useState(0)
  const lastId = robotId ? lastByRobot.get(robotId) : undefined
  const last: CommandInfo | undefined = lastId ? s.commands.get(lastId) : undefined
  const error = robotId ? errorByRobot.get(robotId) : undefined

  async function send(action: Action, target?: [number, number]): Promise<void> {
    if (!robotId) return
    errorByRobot.delete(robotId)
    lastByRobot.delete(robotId)
    force((n) => n + 1)
    try {
      const c = await live.command(robotId, action, target)
      lastByRobot.set(robotId, c.id)
    } catch (e) {
      errorByRobot.set(robotId, e instanceof ApiError ? e.message : '명령을 보내지 못했습니다.')
    }
    force((n) => n + 1)
  }
  return { send, last, error }
}

export function commandStatusText(name: string, c: CommandInfo | undefined, error?: string): string {
  if (error) return error
  if (!c) return ''
  switch (c.status) {
    case 'pending':
      return '보내는 중'
    case 'accepted':
      return c.action === 'goto' || c.action === 'return_to_dock' ? '수락됨, 가는 중' : '수락됨'
    case 'completed':
      return '도착함'
    case 'rejected':
      return `거절됨: ${REJECT_KO[c.reason ?? ''] ?? c.reason ?? ''}`
    case 'timeout':
      return `응답 없음: ${name}가 3초 안에 응답하지 않았습니다. 연결 상태를 확인하세요.`
    case 'demo':
      return '시연 모드라 실제로 전달하지 않았습니다.'
  }
}
