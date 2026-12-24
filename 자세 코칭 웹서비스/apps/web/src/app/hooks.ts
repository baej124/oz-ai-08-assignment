// 여러 화면이 함께 쓰는 훅
import { useEffect, useState, useSyncExternalStore } from "react";
import type { OutboxStatus } from "../offline/outbox";
import { getOutbox } from "./runtime";

/** 브라우저가 알려 주는 연결 상태 */
export function useOnline(): boolean {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener("online", cb);
      window.addEventListener("offline", cb);
      return () => {
        window.removeEventListener("online", cb);
        window.removeEventListener("offline", cb);
      };
    },
    () => navigator.onLine,
  );
}

/** 저장 대기열의 상태(남은 요청 수) */
export function useOutboxStatus(userId: string): OutboxStatus {
  const box = getOutbox(userId);
  const [snap, setSnap] = useState(box.status);
  useEffect(() => box.subscribe(setSnap), [box]);
  return snap;
}
