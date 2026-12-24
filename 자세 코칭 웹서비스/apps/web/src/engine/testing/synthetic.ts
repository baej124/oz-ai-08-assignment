// SPEC 3.2의 합성 신호: 10회 세트, 잡음·누락 프레임·순간 튐·덜 내려간 반복.
// 생성 규칙은 엔진의 임계값을 보기 전에 정했다. 임계값을 맞추려고 이 값을 바꾸지 않는다.
import { gaussian, makeRng, uniform, type Rng } from "./rng";

export interface Condition {
  name: string;
  noiseDeg: number;
  dropRate: number;
  spikeRate: number;
}

export const CONDITIONS = {
  good: { name: "좋은 환경", noiseDeg: 3, dropRate: 0.02, spikeRate: 0 },
  moderate: { name: "보통 환경", noiseDeg: 6, dropRate: 0.05, spikeRate: 0.01 },
  poor: { name: "나쁜 환경", noiseDeg: 9, dropRate: 0.1, spikeRate: 0.03 },
} as const satisfies Record<string, Condition>;

export interface Sample {
  tMs: number;
  deg: number;
}

export interface SyntheticSet {
  samples: Sample[];
  /** 준비 자세 각도 */
  theta0: number;
  /** 평소 깊이(준비 자세 기준 이동량) */
  depth: number;
  /** 실제 반복 수 */
  reps: number;
}

export interface MotionPlan {
  theta0: number;
  depth: number;
  /** [시작 s, 끝 s, 최대 이동량] */
  reps: Array<[number, number, number]>;
  totalS: number;
}

/** 반복 계획. 80%는 평소 깊이, 20%는 덜 내려간 반복 */
export function planSet(rng: Rng, repCount = 10): MotionPlan {
  const theta0 = uniform(rng, 5, 15);
  const depth = uniform(rng, 70, 110);
  const reps: Array<[number, number, number]> = [];
  let t = 2.0; // 준비 자세
  for (let i = 0; i < repCount; i++) {
    const dur = uniform(rng, 1.5, 4.0);
    const peak = rng() < 0.2 ? depth * uniform(rng, 0.55, 0.8) : depth * uniform(rng, 0.95, 1.05);
    reps.push([t, t + dur, peak]);
    t += dur + uniform(rng, 0.4, 1.5);
  }
  return { theta0, depth, reps, totalS: t + 1.5 };
}

/** 계획의 t초 시점 각도(잡음 없음). 반복 하나는 올렸다 내리는 코사인 모양 */
export function angleAt(plan: MotionPlan, tS: number): number {
  for (const [s, e, peak] of plan.reps) {
    if (tS >= s && tS <= e) {
      const phase = (tS - s) / (e - s);
      return plan.theta0 + peak * 0.5 * (1 - Math.cos(2 * Math.PI * phase));
    }
  }
  return plan.theta0;
}

export function sampleSet(plan: MotionPlan, fps: number, cond: Condition | null, rng: Rng): Sample[] {
  const out: Sample[] = [];
  const n = Math.floor(plan.totalS * fps);
  for (let i = 0; i <= n; i++) {
    const tS = i / fps;
    if (cond && rng() < cond.dropRate) continue;
    let deg = angleAt(plan, tS);
    if (cond) {
      deg += gaussian(rng, cond.noiseDeg);
      if (rng() < cond.spikeRate) deg += (rng() < 0.5 ? -1 : 1) * uniform(rng, 20, 60);
    }
    out.push({ tMs: tS * 1000, deg });
  }
  return out;
}

export function makeSyntheticSet(seed: number, cond: Condition, fps = 30): SyntheticSet {
  const rng = makeRng(seed);
  const plan = planSet(rng);
  return { samples: sampleSet(plan, fps, cond, rng), theta0: plan.theta0, depth: plan.depth, reps: plan.reps.length };
}
