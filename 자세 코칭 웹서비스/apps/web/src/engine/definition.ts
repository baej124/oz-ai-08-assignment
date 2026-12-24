// 운동 정의(SPEC 4장)를 검사하고 엔진이 쓰는 형태로 바꾼다.
// 형식은 exercises/exercise.schema.json과 같고, 서버 쪽 시험이 같은 YAML을 JSON Schema로도 검사한다.
import { z } from "zod";
import { compileExpression, RuleSyntaxError, type CompiledExpr } from "./rules";
import type { Metric, SideMode } from "./metrics";
import type { Joint, View } from "./types";

/** SPEC 7.3: 부분 반복은 시작값 + 20° 초과 */
export const PARTIAL_MIN_DEG = 20;
/** SPEC 7.4: 기준 측정 3회의 차이가 20°를 넘으면 다시 측정 */
export const CALIBRATION_SPREAD_DEG = 20;
/** SPEC 7.5: 규칙 위반이 0.3초 이상 이어질 때만 안내 */
export const DEFAULT_HOLD_S = 0.3;
/** 준비 자세 2초 동안 허용하는 흔들림 = 이력 구간 × 1.25 (개발용 초기값) */
export const READY_SPREAD_FACTOR = 1.25;

export class ExerciseDefinitionError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ExerciseDefinitionError";
  }
}

const joint = z.enum(["shoulder", "hip", "knee", "ankle", "heel", "foot_index"]);
const slug = z.string().regex(/^[a-z][a-z0-9_]*$/);
const positive = z.number().positive();

const degRep = z.strictObject({
  start_deg: positive,
  hysteresis_deg: positive,
  min_duration_s: positive,
  max_duration_s: positive,
  // 측정 오차보다 작은 차이로 안내하지 않는다(SPEC 4장)
  full_tolerance_deg: z.number().min(10),
});

const ratioRep = z.strictObject({
  start_ratio: positive,
  hysteresis_ratio: positive,
  min_duration_s: positive,
  max_duration_s: positive,
  full_tolerance_ratio: z.number().min(0.05),
  partial_min_ratio: positive,
  calibration_spread_ratio: positive,
});

const schema = z.strictObject({
  id: slug,
  version: z.number().int().min(1),
  name: z.string().min(1).max(20),
  view: z.enum(["side", "front"]),
  reviewed: z.boolean(),
  primary_signal: z.strictObject({
    metric: z.enum(["knee_flexion", "hip_flexion", "trunk_forward", "pelvis_tilt", "pelvis_shift"]),
    side: z.enum(["nearest", "left", "right", "moving"]),
    direction: z.enum(["increase", "decrease"]),
  }),
  rep: z.union([degRep, ratioRep]),
  quality: z.strictObject({
    min_visibility: z.number().min(0).max(1),
    max_gap_s: positive,
    required: z.array(joint).min(1),
  }),
  rules: z.array(
    z.strictObject({
      id: slug,
      when: z.string().min(1).max(200),
      hold_s: z.number().min(0).optional(),
      priority: z.number().int().min(1).max(9),
      cue: z.string().min(1).max(30),
    }),
  ),
  safety: z.strictObject({ note: z.string().min(1), aid: z.string().min(1).optional() }),
});

export interface RepSpec {
  unit: "deg" | "ratio";
  start: number;
  hysteresis: number;
  minDurationS: number;
  maxDurationS: number;
  fullTolerance: number;
  partialMin: number;
  calibrationSpread: number;
  readySpread: number;
}

export interface CompiledRule {
  id: string;
  scope: "rep" | "frame";
  holdS: number;
  priority: number;
  cue: string;
  expr: CompiledExpr;
}

export interface ExerciseDefinition {
  id: string;
  version: number;
  name: string;
  view: View;
  reviewed: boolean;
  signal: { metric: Metric; side: SideMode; direction: "increase" | "decrease" };
  rep: RepSpec;
  quality: { minVisibility: number; maxGapS: number; required: Joint[] };
  rules: CompiledRule[];
  safetyNote: string;
  /** 필요한 보조물(의자 등). 없으면 null */
  aid: string | null;
}

type Raw = z.infer<typeof schema>;

function normalizeRep(id: string, raw: Raw): RepSpec {
  const r = raw.rep;
  const isShift = raw.primary_signal.metric === "pelvis_shift";
  if ("start_ratio" in r) {
    if (!isShift) throw new ExerciseDefinitionError(`${id}: *_ratio 임계값은 pelvis_shift 운동에만 씁니다.`);
    return {
      unit: "ratio",
      start: r.start_ratio,
      hysteresis: r.hysteresis_ratio,
      minDurationS: r.min_duration_s,
      maxDurationS: r.max_duration_s,
      fullTolerance: r.full_tolerance_ratio,
      partialMin: r.partial_min_ratio,
      calibrationSpread: r.calibration_spread_ratio,
      readySpread: r.hysteresis_ratio * READY_SPREAD_FACTOR,
    };
  }
  if (isShift) throw new ExerciseDefinitionError(`${id}: pelvis_shift 운동은 *_ratio 임계값을 써야 합니다.`);
  return {
    unit: "deg",
    start: r.start_deg,
    hysteresis: r.hysteresis_deg,
    minDurationS: r.min_duration_s,
    maxDurationS: r.max_duration_s,
    fullTolerance: r.full_tolerance_deg,
    partialMin: PARTIAL_MIN_DEG,
    calibrationSpread: CALIBRATION_SPREAD_DEG,
    readySpread: r.hysteresis_deg * READY_SPREAD_FACTOR,
  };
}

function compileRules(id: string, raw: Raw): CompiledRule[] {
  const seen = new Set<string>();
  return raw.rules.map((r) => {
    if (seen.has(r.id)) throw new ExerciseDefinitionError(`${id}: 규칙 ID '${r.id}'가 중복됩니다.`);
    seen.add(r.id);
    let expr: CompiledExpr;
    try {
      expr = compileExpression(r.when);
    } catch (e) {
      if (e instanceof RuleSyntaxError) throw new ExerciseDefinitionError(`${id}/${r.id}: ${e.message}`);
      throw e;
    }
    if (expr.scope === "rep" && r.hold_s !== undefined) {
      throw new ExerciseDefinitionError(`${id}/${r.id}: 반복이 끝날 때 판정하는 규칙에는 hold_s를 쓰지 않습니다.`);
    }
    return { id: r.id, scope: expr.scope, holdS: r.hold_s ?? (expr.scope === "frame" ? DEFAULT_HOLD_S : 0), priority: r.priority, cue: r.cue, expr };
  });
}

export function parseExerciseDefinition(input: unknown): ExerciseDefinition {
  const parsed = schema.safeParse(input);
  if (!parsed.success) {
    const where = typeof input === "object" && input && "id" in input ? String((input as { id: unknown }).id) : "운동 정의";
    const detail = parsed.error.issues.map((i) => `${i.path.join(".") || "(전체)"}: ${i.message}`).join("; ");
    throw new ExerciseDefinitionError(`${where}: ${detail}`);
  }
  const raw = parsed.data;
  if (raw.rep.max_duration_s <= raw.rep.min_duration_s) {
    throw new ExerciseDefinitionError(`${raw.id}: max_duration_s는 min_duration_s보다 커야 합니다.`);
  }
  return {
    id: raw.id,
    version: raw.version,
    name: raw.name,
    view: raw.view,
    reviewed: raw.reviewed,
    signal: { ...raw.primary_signal },
    rep: normalizeRep(raw.id, raw),
    quality: { minVisibility: raw.quality.min_visibility, maxGapS: raw.quality.max_gap_s, required: [...raw.quality.required] },
    rules: compileRules(raw.id, raw),
    safetyNote: raw.safety.note,
    aid: raw.safety.aid ?? null,
  };
}
