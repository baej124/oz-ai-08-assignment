// 운동 화면(DESIGN 7.3). 2~3 m 떨어져서 보는 화면: 횟수, 목표 호, 안내문 세 가지만 보인다.
import { useEffect, useRef, type CSSProperties, type ReactNode, type RefObject } from "react";
import type { Metric } from "../../../engine/metrics";
import type { Landmark, Side } from "../../../engine/types";
import { arcAnchor, type ArcModel } from "./arc";
import { drawOverlay } from "./drawOverlay";
import { STAGE_TEXT } from "./labels";

export interface WorkoutStageProps {
  videoRef: RefObject<HTMLVideoElement | null>;
  /** 영상 가로÷세로. 영상과 그림이 같은 상자를 쓰도록 맞춘다 */
  aspect: number;
  /** 영상을 거울처럼 보여준다(측정은 원래 좌우) */
  mirrored: boolean;
  arc: ArcModel | null;
  metric: Metric;
  side: Side | null;
  landmarks: readonly Landmark[] | null;
  /** 뼈대 선. 기본은 끈다(DESIGN 7.3). 카메라 준비 확인에서는 윤곽으로 켠다 */
  showSkeleton: boolean;
  /** 큰 숫자. 기준 측정 중에는 "1/3". 빈 문자열이면 숨긴다 */
  count: string;
  countCaption: string | null;
  /** 안내문(4초 뒤 사라짐). 없으면 자리를 비워 둔다 */
  cue: string | null;
  /** 가림, 화면 벗어남 등 바로 알릴 문장 */
  alert: string | null;
  cameraOn: boolean;
  onStop: () => void;
  /** 화면 위에 덧붙일 것(개발용 측정 표시 등) */
  children?: ReactNode;
}

const FILL_MS = 200;

export function WorkoutStage({
  videoRef,
  aspect,
  mirrored,
  arc,
  metric,
  side,
  landmarks,
  showSkeleton,
  count,
  countCaption,
  cue,
  alert,
  cameraOn,
  onStop,
  children,
}: WorkoutStageProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const fillStart = useRef<number | null>(null);
  const reducedMotion = useRef(false);

  useEffect(() => {
    reducedMotion.current = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }, []);

  // 중지: Esc와 Space(DESIGN 7.3)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      if (e.key === "Escape" || e.key === " ") {
        e.preventDefault();
        onStop();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onStop]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const skeleton = showSkeleton ? landmarks : null;
    if (!arc) {
      // 준비 확인 중: 윤곽만
      drawOverlay(ctx, w, h, {
        model: { state: "ready", fraction: 0, bandStart: null, filled: false },
        anchor: null,
        fillProgress: 1,
        skeleton,
        mirrored: mirrored,
      });
      return;
    }
    const now = performance.now();
    if (arc.filled) fillStart.current ??= now;
    else fillStart.current = null;
    const fillProgress = reducedMotion.current || fillStart.current === null ? 1 : (now - fillStart.current) / FILL_MS;
    const anchor = landmarks ? arcAnchor(landmarks, metric, side, w, h, mirrored) : null;
    drawOverlay(ctx, w, h, { model: arc, anchor, fillProgress, skeleton, mirrored: mirrored });
  });

  return (
    <div className="stage">
      <div className="stage-media" style={{ "--aspect": aspect } as CSSProperties}>
        <video ref={videoRef} className={mirrored ? "stage-video mirrored" : "stage-video"} playsInline muted />
        <canvas ref={canvasRef} className="stage-canvas" aria-hidden="true" />
      </div>

      {cameraOn && (
        <div className="stage-camera" role="status">
          <span aria-hidden="true">●</span> {STAGE_TEXT.cameraOn}
        </div>
      )}

      {count !== "" && (
        <div className="stage-count" aria-live="polite" aria-atomic="true">
          <div className="stage-count-number">{count}</div>
          {countCaption && <div className="stage-count-caption">{countCaption}</div>}
        </div>
      )}

      <div className="stage-bottom">
        <div className="stage-alert" role="alert">
          {alert}
        </div>
        <div className={cue ? "stage-cue" : "stage-cue empty"} aria-live="polite">
          {cue}
        </div>
        <button type="button" className="stage-stop" onClick={onStop} aria-keyshortcuts="Escape Space">
          {STAGE_TEXT.stop}
        </button>
      </div>

      <div className="stage-privacy">{STAGE_TEXT.privacy}</div>
      {children}
    </div>
  );
}
