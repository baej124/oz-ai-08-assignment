// 카메라 켜기·끄기. 영상은 이 기기 화면에만 쓰고 저장하거나 보내지 않는다(SPEC 9.1).
// 화면을 떠나거나 탭이 가려지면 바로 끈다(SPEC 11.4).
import { useCallback, useEffect, useRef, useState } from "react";

export const CAMERA_CONSTRAINTS: MediaStreamConstraints = {
  audio: false,
  video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
};

/** 카메라 오류를 무슨 일이 있었는지 + 무엇을 하면 되는지로 바꾼다(DESIGN 9장). */
export function cameraErrorMessage(err: unknown): string {
  const name = err instanceof DOMException || err instanceof Error ? err.name : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return "카메라를 쓸 수 없어요. 주소창 왼쪽의 카메라 아이콘에서 허용해 주세요.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "카메라를 찾을 수 없어요. 카메라가 연결되어 있는지 확인해 주세요.";
    case "NotReadableError":
    case "AbortError":
      return "다른 프로그램이 카메라를 쓰고 있어요. 그 프로그램을 닫고 다시 시도해 주세요.";
    default:
      return "카메라를 켜지 못했어요. 페이지를 새로 고친 뒤 다시 시도해 주세요.";
  }
}

export function stopStream(stream: MediaStream | null): void {
  for (const t of stream?.getTracks() ?? []) t.stop();
}

export type CameraState =
  | { status: "off" }
  | { status: "starting" }
  | { status: "on"; stream: MediaStream }
  | { status: "error"; message: string }
  /** 탭을 떠나 꺼졌다. 다시 켜려면 회원이 직접 누른다. */
  | { status: "paused" };

/** enabled인 동안 카메라를 켠다. 화면을 떠나거나 탭이 가려지면 끈다. */
export function useCamera(enabled: boolean): { state: CameraState; restart: () => void } {
  const [state, setState] = useState<CameraState>(enabled ? { status: "starting" } : { status: "off" });
  const [attempt, setAttempt] = useState(0);
  const [prevEnabled, setPrevEnabled] = useState(enabled);
  const streamRef = useRef<MediaStream | null>(null);

  // enabled가 바뀌면 렌더 중에 상태를 맞춘다(effect 안에서 바로 바꾸지 않는다).
  if (enabled !== prevEnabled) {
    setPrevEnabled(enabled);
    setState(enabled ? { status: "starting" } : { status: "off" });
  }

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    navigator.mediaDevices.getUserMedia(CAMERA_CONSTRAINTS).then(
      (stream) => {
        if (cancelled) {
          stopStream(stream);
          return;
        }
        streamRef.current = stream;
        setState({ status: "on", stream });
      },
      (err: unknown) => {
        if (!cancelled) setState({ status: "error", message: cameraErrorMessage(err) });
      },
    );

    const leave = () => {
      stopStream(streamRef.current);
      streamRef.current = null;
      setState({ status: "paused" });
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") leave();
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", leave);

    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", leave);
      stopStream(streamRef.current);
      streamRef.current = null;
    };
  }, [enabled, attempt]);

  const restart = useCallback(() => {
    setState({ status: "starting" });
    setAttempt((a) => a + 1);
  }, []);
  return { state, restart };
}
