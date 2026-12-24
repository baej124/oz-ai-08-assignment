// 화면 전체가 함께 쓰는 것: 서버 상태 캐시(TanStack Query), 저장 대기열, 음성.
import { QueryClient } from "@tanstack/react-query";
import { api, ApiError, type RepIn, type SetOut, type StopReason } from "../api/client";
import { Outbox, type SetBody, type Transport } from "../offline/outbox";
import { createBrowserVoiceCoach } from "../voice/browser";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // 권한·형식 오류(4xx)는 다시 시도해도 같으므로 바로 보여준다.
      retry: (n, e) => !(e instanceof ApiError && e.status >= 400 && e.status < 500) && n < 2,
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
  },
});

const transport: Transport = {
  createSet: (sessionId: string, body: SetBody) => api<SetOut>(`/sessions/${sessionId}/sets`, { method: "POST", body }),
  saveReps: (setId: string, key: string, reps: RepIn[]) =>
    api(`/sets/${setId}/reps:batch`, { method: "POST", body: { reps }, headers: { "Idempotency-Key": key } }),
  finish: (sessionId: string, stop: StopReason | null) =>
    stop === null
      ? api(`/sessions/${sessionId}/complete`, { method: "POST" })
      : api(`/sessions/${sessionId}/stop`, { method: "POST", body: { reason: stop } }),
};

const RETRY_MS = 3000;
let current: { userId: string; box: Outbox; timer: number } | null = null;

/**
 * 로그인한 사람의 저장 대기열. 이 기기의 localStorage에 사람마다 따로 둔다.
 * 다시 연결되면(online) 바로, 그 밖에는 3초마다 남은 것을 보낸다.
 */
export function getOutbox(userId: string): Outbox {
  if (current?.userId === userId) return current.box;
  if (current) window.clearInterval(current.timer);
  const box = new Outbox(`lbc.outbox.v1.${userId}`, window.localStorage, transport);
  const timer = window.setInterval(() => {
    if (box.status.pending > 0) void box.flush();
  }, RETRY_MS);
  current = { userId, box, timer };
  if (box.status.pending > 0) void box.flush();
  return box;
}

if (typeof window !== "undefined") {
  window.addEventListener("online", () => void current?.box.flush());
}

let voiceCtl: ReturnType<typeof createBrowserVoiceCoach> | null = null;

/** 음성과 효과음. 브라우저는 사람이 누른 뒤에만 소리를 내므로 "소리 확인"·"운동 시작"에서 unlock한다. */
export function getVoice(): ReturnType<typeof createBrowserVoiceCoach> {
  voiceCtl ??= createBrowserVoiceCoach();
  return voiceCtl;
}
