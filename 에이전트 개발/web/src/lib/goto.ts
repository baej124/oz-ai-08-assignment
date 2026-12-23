// 지도에서 고른 목적지. 지도와 선택한 로봇 패널이 함께 쓴다.
import { useSyncExternalStore } from 'react'

let target: [number, number] | null = null
const listeners = new Set<() => void>()

export function setGotoTarget(t: [number, number] | null): void {
  target = t
  listeners.forEach((l) => l())
}

export function useGotoTarget(): [number, number] | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => target,
  )
}
