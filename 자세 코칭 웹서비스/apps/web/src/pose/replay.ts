// 관절 좌표 기록 파일(PLAN P4 자동 시험 입력). MediaPipe 대신 기록된 좌표를 시각에 맞춰 내보낸다.
// 시험용 빌드(VITE_POSE_REPLAY=1)에서만 화면에 연결한다. 배포 빌드에는 들어가지 않는다.
import type { Landmark } from "../engine/types";
import type { PoseResult } from "./poseClient";

export const RECORDING_FORMAT = "lbc-pose-recording/1";

/** 보이는 관절만 [번호, x, y, visibility]로 적는다. 나머지는 보이지 않음(visibility 0) */
export type SparseLandmark = [index: number, x: number, y: number, visibility: number];

export interface PoseRecording {
  format: typeof RECORDING_FORMAT;
  /** 무엇을 기록했는지(사람이 읽는 설명) */
  description: string;
  width: number;
  height: number;
  landmarkCount: number;
  frames: { t: number; poses: SparseLandmark[][] }[];
}

const round = (v: number) => Math.round(v * 10000) / 10000;

export function encodeLandmarks(lms: readonly Landmark[]): SparseLandmark[] {
  const out: SparseLandmark[] = [];
  lms.forEach((l, i) => {
    const v = l.visibility ?? 1;
    if (v > 0) out.push([i, round(l.x), round(l.y), round(v)]);
  });
  return out;
}

export function decodeLandmarks(sparse: readonly SparseLandmark[], count: number): Landmark[] {
  const lms: Landmark[] = Array.from({ length: count }, () => ({ x: 0.5, y: 0.5, visibility: 0 }));
  for (const [i, x, y, v] of sparse) if (i >= 0 && i < count) lms[i] = { x, y, visibility: v };
  return lms;
}

export function parseRecording(data: unknown): PoseRecording {
  const r = data as Partial<PoseRecording> | null;
  if (!r || r.format !== RECORDING_FORMAT || !Array.isArray(r.frames) || !r.width || !r.height || !r.landmarkCount) {
    throw new Error("관절 좌표 기록 파일의 형식이 맞지 않습니다.");
  }
  return r as PoseRecording;
}

export interface ReplayTimers {
  setTimeout(fn: () => void, ms: number): number;
  clearTimeout(id: number): void;
}

/**
 * 기록의 시각(t, ms)에 맞춰 결과를 내보낸다. speed 배로 빨리 재생해도 결과의 시각은 기록 그대로라서
 * 측정 엔진이 보는 시간(반복 길이, 유지 시간)은 같다.
 */
export class ReplayPlayer {
  private i = 0;
  private timer: number | null = null;
  private stopped = false;

  constructor(
    private readonly rec: PoseRecording,
    private readonly onResult: (r: PoseResult) => void,
    private readonly o: { speed?: number; onEnd?: () => void; timers?: ReplayTimers } = {},
  ) {}

  private get timers(): ReplayTimers {
    return this.o.timers ?? { setTimeout: (fn, ms) => window.setTimeout(fn, ms), clearTimeout: (id) => window.clearTimeout(id) };
  }

  start(): void {
    this.stopped = false;
    this.schedule(0);
  }

  private schedule(delayMs: number): void {
    this.timer = this.timers.setTimeout(() => this.tick(), delayMs);
  }

  private tick(): void {
    if (this.stopped) return;
    const f = this.rec.frames[this.i];
    if (!f) {
      this.o.onEnd?.();
      return;
    }
    this.onResult({
      tMs: f.t,
      width: this.rec.width,
      height: this.rec.height,
      poses: f.poses.map((p) => decodeLandmarks(p, this.rec.landmarkCount)),
      inferMs: 0,
      latencyMs: 0,
    });
    this.i += 1;
    const next = this.rec.frames[this.i];
    if (!next) {
      this.o.onEnd?.();
      return;
    }
    this.schedule(Math.max(0, (next.t - f.t) / (this.o.speed ?? 1)));
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) this.timers.clearTimeout(this.timer);
    this.timer = null;
  }
}
