// 운동 화면의 자세 입력: 카메라 → Worker 자세 추정 → 결과.
// 시험용 빌드(VITE_POSE_REPLAY=1)에서 관절 좌표 기록 주소가 있으면 카메라 대신 기록을 재생한다(PLAN P4).
// 영상과 관절 좌표는 이 기기 안에서만 쓴다. 서버로 보내는 코드는 없다(SPEC 9.1).
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { useCamera } from "./camera";
import { meanLuma } from "./cameraCheck";
import { PoseEstimator, type PoseResult } from "./poseClient";

/** 이 값보다 느린 상태가 이어지면 기기 성능 안내를 보인다(DESIGN 9장) */
const SLOW_FPS = 15;
const SLOW_FOR_MS = 5000;
const LUMA_EVERY_MS = 500;

export const REPLAY_URL_KEY = "lbc.replay.url";
export const REPLAY_SPEED_KEY = "lbc.replay.speed";

interface ReplayConfig {
  url: string;
  speed: number;
}

/** 시험용 빌드에서만 값이 있다. 배포 빌드에서는 이 조건이 false로 바뀌어 기록 재생 코드가 빠진다. */
function replayConfig(): ReplayConfig | null {
  if (import.meta.env.VITE_POSE_REPLAY !== "1") return null;
  const url = sessionStorage.getItem(REPLAY_URL_KEY);
  if (!url) return null;
  return { url, speed: Number(sessionStorage.getItem(REPLAY_SPEED_KEY)) || 1 };
}

export type PoseInputStatus = "starting" | "running" | "paused" | "error";

export interface PoseInput {
  videoRef: RefObject<HTMLVideoElement | null>;
  status: PoseInputStatus;
  /** 오류·멈춤 안내(무슨 일 + 무엇을 하면 되는지) */
  message: string | null;
  /** 영상 가로÷세로 */
  aspect: number;
  /** 카메라 영상이면 거울처럼 보여준다 */
  mirrored: boolean;
  cameraOn: boolean;
  /** 측정이 느린 상태가 이어짐 */
  slow: boolean;
  restart: () => void;
}

/** active인 동안 자세 결과를 onResult로 넘긴다. luma는 영상 평균 밝기(모르면 null). */
export function usePoseInput(active: boolean, onResult: (r: PoseResult, luma: number | null) => void): PoseInput {
  const [replay] = useState(replayConfig);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [aspect, setAspect] = useState(16 / 9);
  const [modelReady, setModelReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [slow, setSlow] = useState(false);
  const estimatorRef = useRef<PoseEstimator | null>(null);
  const onResultRef = useRef(onResult);
  const lumaRef = useRef<{ at: number; value: number | null; canvas: HTMLCanvasElement | null }>({ at: -Infinity, value: null, canvas: null });

  useEffect(() => {
    onResultRef.current = onResult;
  }, [onResult]);

  const cam = useCamera(active && replay === null);
  const stream = cam.state.status === "on" ? cam.state.stream : null;

  const sampleLuma = useCallback((now: number): number | null => {
    const s = lumaRef.current;
    const v = videoRef.current;
    if (!v || now - s.at < LUMA_EVERY_MS || v.readyState < 2) return s.value;
    s.at = now;
    s.canvas ??= document.createElement("canvas");
    s.canvas.width = 32;
    s.canvas.height = 18;
    const ctx = s.canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return s.value;
    ctx.drawImage(v, 0, 0, 32, 18);
    s.value = meanLuma(ctx.getImageData(0, 0, 32, 18).data);
    return s.value;
  }, []);

  // 시험용: 관절 좌표 기록 재생
  useEffect(() => {
    // 앞의 조건은 빌드할 때 정해진다. 배포 빌드에서는 아래 코드(기록 재생 모듈 포함)가 통째로 빠진다.
    if (import.meta.env.VITE_POSE_REPLAY !== "1" || !active || !replay) return;
    let player: { stop(): void } | null = null;
    let cancelled = false;
    void (async () => {
      try {
        const { parseRecording, ReplayPlayer } = await import("./replay");
        const res = await fetch(replay.url);
        const rec = parseRecording(await res.json());
        if (cancelled) return;
        setAspect(rec.width / rec.height);
        const p = new ReplayPlayer(rec, (r) => onResultRef.current(r, null), { speed: replay.speed });
        player = p;
        p.start();
        setModelReady(true);
      } catch (e) {
        setError(`관절 좌표 기록을 읽지 못했어요: ${e instanceof Error ? e.message : String(e)}`);
      }
    })();
    return () => {
      cancelled = true;
      player?.stop();
      setModelReady(false);
    };
  }, [active, replay]);

  // 자세 추정 Worker
  useEffect(() => {
    if (!active || replay) return;
    const est = new PoseEstimator({
      variant: "full",
      delegate: "GPU",
      onResult: (r) => onResultRef.current(r, sampleLuma(performance.now())),
      onError: (_message, fatal) => {
        if (fatal) setError("자세를 재는 기능을 시작하지 못했어요. 페이지를 새로 고친 뒤 다시 시도해 주세요.");
      },
    });
    estimatorRef.current = est;
    est.ready.then(
      () => setModelReady(true),
      () => setError("자세를 재는 기능을 시작하지 못했어요. 페이지를 새로 고친 뒤 다시 시도해 주세요."),
    );
    let slowSince: number | null = null;
    const timer = window.setInterval(() => {
      const s = est.stats();
      const now = performance.now();
      if (s.sent > 30 && s.fps < SLOW_FPS) {
        slowSince ??= now;
        if (now - slowSince > SLOW_FOR_MS) setSlow(true);
      } else {
        slowSince = null;
        setSlow(false);
      }
    }, 1000);
    return () => {
      window.clearInterval(timer);
      est.dispose();
      estimatorRef.current = null;
      setModelReady(false);
      setSlow(false);
    };
  }, [active, replay, sampleLuma]);

  // 카메라 영상 연결
  useEffect(() => {
    const v = videoRef.current;
    if (!active || replay || !v || !stream) return;
    v.srcObject = stream;
    const onMeta = () => v.videoWidth && setAspect(v.videoWidth / v.videoHeight);
    v.addEventListener("loadedmetadata", onMeta);
    v.play().catch(() => setError("카메라 영상을 재생하지 못했어요. 페이지를 새로 고친 뒤 다시 시도해 주세요."));
    return () => {
      v.removeEventListener("loadedmetadata", onMeta);
      v.pause();
      v.srcObject = null;
    };
  }, [active, replay, stream]);

  // 모델과 영상이 모두 준비되면 프레임을 넘긴다.
  useEffect(() => {
    const v = videoRef.current;
    const est = estimatorRef.current;
    if (!active || replay || !modelReady || !stream || !v || !est) return;
    est.attach(v, "camera");
    return () => est.detach();
  }, [active, replay, modelReady, stream]);

  let status: PoseInputStatus = "starting";
  let message: string | null = error;
  if (error) status = "error";
  else if (!replay && cam.state.status === "error") {
    status = "error";
    message = cam.state.message;
  } else if (!replay && cam.state.status === "paused") {
    status = "paused";
    message = "화면을 떠나서 카메라를 껐어요. 이어서 하려면 카메라 다시 켜기를 눌러 주세요.";
  } else if (modelReady && (replay || stream)) status = "running";

  return {
    videoRef,
    status,
    message,
    aspect,
    mirrored: replay === null,
    cameraOn: replay === null && stream !== null,
    slow,
    restart: cam.restart,
  };
}
