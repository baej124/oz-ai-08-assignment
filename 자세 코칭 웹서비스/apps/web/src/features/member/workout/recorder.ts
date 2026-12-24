// 측정 엔진의 사건을 서버 저장 요청으로 바꾼다(SPEC 10). 반복별 측정값만 보낸다.
// 영상, 관절 좌표, 프레임별 각도는 넣지 않는다(SPEC 9.1). 반복마다 8채널 신호(features, 64×8)만 붙인다(SPEC 8.2).
import type { RepIn } from "../../../api/client";
import type { ExerciseDefinition } from "../../../engine/definition";
import type { EncodedFeatures } from "../../../engine/repFeatureBuffer";
import type { SessionEvent } from "../../../engine/session";
import { newId, type NewOp } from "../../../offline/outbox";

export interface OpSink {
  enqueue(op: NewOp): void;
}

/** 반복 구간의 8채널 특징을 만드는 곳(RepFeatureBuffer). 만들 수 없으면 null */
export interface FeatureSource {
  featuresFor(startMs: number, endMs: number): EncodedFeatures | null;
}

/** 운동 하나(같은 운동의 여러 세트)를 기록한다. 세트는 기준 측정이 끝나야 만든다. */
export class ExerciseRecorder {
  private localSetId: string | null = null;
  private seq = 0;
  private originMs: number | null = null;
  private calibration: Record<string, number | number[]> | null = null;
  /** 지금 세트에 저장한 반복 수(측정 못 함 포함) */
  saved = 0;

  constructor(
    private readonly sessionId: string,
    private readonly def: ExerciseDefinition,
    private readonly sink: OpSink,
    private readonly makeKey: () => string = () => newId("reps"),
    private readonly features: FeatureSource | null = null,
  ) {}

  get hasSet(): boolean {
    return this.localSetId !== null;
  }

  /** 프레임마다 그 프레임의 엔진 사건을 넘긴다. */
  handle(events: readonly SessionEvent[], tMs: number): void {
    this.originMs ??= tMs;
    for (const e of events) {
      switch (e.type) {
        case "calibrated":
          this.calibration = { d_cal: e.dCal, target: e.target, peaks: [...e.peaks] };
          this.openSet(e.target);
          break;
        case "rep": {
          const features = this.features?.featuresFor(e.startMs, e.endMs) ?? null;
          this.push({
            result: e.result,
            started_at_ms: this.rel(e.startMs),
            duration_ms: Math.max(1, Math.round(e.durationMs)),
            peak: round(e.peak),
            quality: round(Math.min(1, Math.max(0, e.quality))),
            cues: [...e.cues],
            ...(features ? { features } : {}),
          });
          break;
        }
        case "rep_unmeasured":
          // 기준 측정 중(세트를 만들기 전)의 측정 못 함은 저장하지 않는다.
          this.push({
            result: "unmeasured",
            started_at_ms: this.rel(e.startMs),
            duration_ms: Math.max(1, Math.round(e.endMs - e.startMs)),
            peak: null,
            quality: null,
            cues: [],
          });
          break;
        default:
          break;
      }
    }
  }

  /** 같은 운동의 다음 세트. 목표는 지금 목표(회원이 낮췄으면 낮춘 값)를 쓴다. */
  nextSet(target: number | null): void {
    if (this.calibration === null) return;
    this.openSet(target);
  }

  private openSet(target: number | null): void {
    this.localSetId = newId("set");
    this.seq = 0;
    this.saved = 0;
    this.sink.enqueue({
      kind: "set",
      sessionId: this.sessionId,
      localSetId: this.localSetId,
      body: {
        exercise_id: this.def.id,
        exercise_version: this.def.version,
        target: target === null ? null : round(target),
        calibration: this.calibration,
      },
    });
  }

  private rel(ms: number): number {
    return Math.max(0, Math.round(ms - (this.originMs ?? ms)));
  }

  private push(r: Omit<RepIn, "seq">): void {
    if (this.localSetId === null) return;
    this.seq += 1;
    this.saved += 1;
    this.sink.enqueue({
      kind: "reps",
      sessionId: this.sessionId,
      localSetId: this.localSetId,
      key: this.makeKey(),
      reps: [{ ...r, seq: this.seq }],
    });
  }
}

function round(v: number): number {
  return Math.round(v * 1000) / 1000;
}
