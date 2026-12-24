// 개인 기준 측정(SPEC 7.4)과 반복 판정(SPEC 7.3).
// 절대 각도로 합격을 정하지 않고, 그날 잰 개인 기준과 비교한다(SPEC 3.1).

export type RepResult = "full" | "partial" | "shallow";

export interface ClassifyConfig {
  start: number;
  fullTolerance: number;
  /** 부분 반복으로 인정하는 최소 이동량(시작값 기준) */
  partialMin: number;
}

/** 완전: 최대 이동량 ≥ 목표 − 여유. 부분: 시작값 + partialMin 초과. 그 아래는 횟수에 넣지 않음 */
export function classifyRep(peak: number, target: number, cfg: ClassifyConfig): RepResult {
  if (peak >= target - cfg.fullTolerance) return "full";
  if (peak > cfg.start + cfg.partialMin) return "partial";
  return "shallow";
}

export function median(values: readonly number[]): number {
  const s = [...values].sort((a, b) => a - b);
  const m = s.length >> 1;
  const hi = s[m] ?? Number.NaN;
  return s.length % 2 ? hi : ((s[m - 1] ?? Number.NaN) + hi) / 2;
}

export interface ReadyHoldConfig {
  holdS: number;
  /** 유지 구간 안에서 허용하는 값의 범위(최대 − 최소) */
  maxSpread: number;
  maxGapS: number;
}

export interface ReadyHoldResult {
  /** 준비 자세의 신호값 θ0 */
  theta0: number;
  /** 상체 등 기준값(구간 안 중앙값). 값이 없던 항목은 넣지 않는다 */
  baseline: Record<string, number>;
  startMs: number;
  endMs: number;
}

export type HoldVars = Readonly<Record<string, number | undefined>>;

interface HoldSample {
  tMs: number;
  value: number;
  vars: HoldVars;
}

/**
 * 준비 자세를 holdS초 동안 흔들림 없이 유지했는지 본다.
 * 가려지거나 프레임이 maxGapS 넘게 끊기면 처음부터 다시 잰다.
 */
export class ReadyHoldDetector {
  private readonly cfg: ReadyHoldConfig;
  private samples: HoldSample[] = [];
  private since: number | null = null;

  constructor(cfg: ReadyHoldConfig) {
    this.cfg = { ...cfg };
  }

  reset(): void {
    this.samples = [];
    this.since = null;
  }

  push(tMs: number, value: number | null, vars: HoldVars): ReadyHoldResult | null {
    if (value === null) {
      this.reset();
      return null;
    }
    const last = this.samples.at(-1);
    if (last && tMs - last.tMs > this.cfg.maxGapS * 1000) this.reset();
    this.since ??= tMs;
    this.samples.push({ tMs, value, vars });
    const windowStart = tMs - this.cfg.holdS * 1000;
    while (this.samples.length > 1 && (this.samples[0]?.tMs ?? windowStart) < windowStart) this.samples.shift();
    if (this.since > windowStart) return null;

    const values = this.samples.map((s) => s.value);
    if (Math.max(...values) - Math.min(...values) > this.cfg.maxSpread) return null;

    const baseline: Record<string, number> = {};
    const keys = new Set(this.samples.flatMap((s) => Object.keys(s.vars)));
    for (const k of keys) {
      const vs = this.samples.map((s) => s.vars[k]).filter((v): v is number => v !== undefined);
      if (vs.length) baseline[k] = median(vs);
    }
    return { theta0: median(values), baseline, startMs: windowStart, endMs: tMs };
  }
}

export type CalibrationResult = { ok: true; dCal: number; target: number } | { ok: false; spread: number };

export const CALIBRATION_REPS = 3;
export const TARGET_RATIO = 0.9;

/** 3회 최대 이동량의 중앙값을 d_cal로, 목표는 0.9·d_cal. 3회의 차이가 maxSpread를 넘으면 다시 측정 */
export function computeCalibration(peaks: readonly number[], cfg: { maxSpread: number }): CalibrationResult {
  if (peaks.length !== CALIBRATION_REPS) throw new Error(`기준 측정은 ${CALIBRATION_REPS}회가 필요합니다.`);
  const spread = Math.max(...peaks) - Math.min(...peaks);
  if (spread > cfg.maxSpread) return { ok: false, spread };
  const dCal = median(peaks);
  return { ok: true, dCal, target: TARGET_RATIO * dCal };
}

/**
 * 목표 변경. 낮추는 것은 바로 반영하고, 올리는 것은 회원이 직접 선택했을 때만 반영한다.
 * 시스템이 측정 결과로 목표를 자동으로 올리지 않는다(SPEC 2장, 7.4).
 */
export function adjustTarget(
  current: number,
  requested: number,
  o: { confirmedIncrease: boolean; min: number },
): number {
  if (requested > current && !o.confirmedIncrease) return current;
  return Math.max(requested, o.min);
}
