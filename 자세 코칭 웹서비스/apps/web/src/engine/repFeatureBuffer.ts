// 반복 1회의 8채널 특징(feat-v1, SPEC 8.2)을 만들기 위한 짧은 기억.
// MediaPipe 월드 좌표에서 관절 8개만 최근 몇 초만큼 기기 메모리에 두고, 반복이 끝나면 그 구간으로 특징을 만든다.
// 관절 좌표 자체는 서버로 보내지 않는다(SPEC 9.1). 보내는 것은 각도 신호 64×8뿐이다.
import { encodeFeatures, repFeatures, toCanonical, type Joints8, type Vec3 } from "./features";

/** MediaPipe 자세 랜드마크 번호: 왼·오른 어깨, 엉덩이, 무릎, 발목(feat-v1 JOINTS8 순서) */
export const MEDIAPIPE_JOINTS8 = [11, 12, 23, 24, 25, 26, 27, 28] as const;

/** 운동 정의의 가장 긴 반복(10초)보다 넉넉하게 둔다. */
export const KEEP_MS = 12_000;

export type WorldPoint = { x: number; y: number; z: number };
export type EncodedFeatures = ReturnType<typeof encodeFeatures>;

const MISSING: Vec3 = [Number.NaN, Number.NaN, Number.NaN];

export class RepFeatureBuffer {
  private readonly t: number[] = [];
  private readonly frames: Joints8[] = [];

  constructor(
    private readonly exerciseId: string,
    private readonly keepMs = KEEP_MS,
  ) {}

  get size(): number {
    return this.t.length;
  }

  /** 프레임마다 부른다. 사람이 없으면 world는 null(그 프레임은 특징 계산에서 빠진다). */
  push(tMs: number, world: readonly WorldPoint[] | null | undefined): void {
    const last = this.t.at(-1);
    if (last !== undefined && tMs <= last) {
      // 시험 영상을 되감은 경우: 이전 기록과 섞지 않는다.
      if (tMs < last) this.clear();
      else return;
    }
    const joints = MEDIAPIPE_JOINTS8.map((i) => {
      const p = world?.[i];
      return p && Number.isFinite(p.x) && Number.isFinite(p.y) && Number.isFinite(p.z) ? toCanonical(p) : MISSING;
    });
    this.t.push(tMs);
    this.frames.push(joints);
    let drop = 0;
    while (drop < this.t.length && tMs - (this.t[drop] ?? tMs) > this.keepMs) drop += 1;
    if (drop > 0) {
      this.t.splice(0, drop);
      this.frames.splice(0, drop);
    }
  }

  /** [startMs, endMs] 구간의 특징. 프레임이 모자라거나 계산할 수 없으면 null */
  featuresFor(startMs: number, endMs: number): EncodedFeatures | null {
    const t: number[] = [];
    const frames: Joints8[] = [];
    this.t.forEach((ms, i) => {
      const f = this.frames[i];
      if (ms >= startMs && ms <= endMs && f) {
        t.push(ms / 1000);
        frames.push(f);
      }
    });
    const x = repFeatures(frames, t, this.exerciseId);
    return x ? encodeFeatures(x) : null;
  }

  clear(): void {
    this.t.length = 0;
    this.frames.length = 0;
  }
}
