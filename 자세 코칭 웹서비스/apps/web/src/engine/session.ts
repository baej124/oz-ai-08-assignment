// 운동 한 세트의 측정 흐름(SPEC 7.1):
// 자세 → 품질 판정 → 화면비 보정·각도 → 필터 → (준비 자세 → 기준 측정 3회 → 운동) → 횟수 판정 → 규칙 → 안내
//
// 순수 계산만 한다. 화면, 음성, 카메라, 저장은 이 결과를 받아 처리한다.
import {
  adjustTarget,
  CALIBRATION_REPS,
  classifyRep,
  computeCalibration,
  ReadyHoldDetector,
} from "./calibration";
import { CueQueue } from "./cueQueue";
import type { CompiledRule, ExerciseDefinition } from "./definition";
import { FRAME_VARIABLES, measureFrame, type FrameMeasure, type FrameVars, type MeasureRefs, type MeasureSpec } from "./metrics";
import { OneEuroFilter } from "./oneEuro";
import { RepCounter, type CounterEvent, type CounterState, type UnmeasuredReason } from "./repCounter";
import type { Env } from "./rules";
import type { Joint, PoseFrame, Side } from "./types";

/** SPEC 7.4: 준비 자세 2초 유지 */
export const READY_HOLD_S = 2;
/** SPEC 7.3: 무효 상태에서 준비 자세 1초 유지 */
export const RECOVER_HOLD_S = 1;

export type Phase = "ready_hold" | "calibrating" | "running";

export type SessionEvent =
  | { type: "phase"; phase: Phase; tMs: number }
  | { type: "baseline"; theta0: number; baseline: FrameVars; side: Side | null; tMs: number }
  | { type: "calibration_rep"; n: number; of: number; peak: number; tMs: number }
  | { type: "calibrated"; dCal: number; target: number; peaks: number[]; tMs: number }
  | { type: "recalibrate"; reason: "inconsistent"; spread: number; peaks: number[]; tMs: number }
  | {
      type: "rep";
      seq: number;
      result: "full" | "partial";
      peak: number;
      target: number;
      startMs: number;
      endMs: number;
      durationMs: number;
      quality: number;
      cues: string[];
    }
  | { type: "rep_ignored"; reason: "too_short" | "shallow"; peak: number; durationMs: number; tMs: number }
  | { type: "rep_unmeasured"; reason: UnmeasuredReason; missing: Joint[]; startMs: number; endMs: number }
  | { type: "occluded"; missing: Joint[]; tMs: number }
  | { type: "cue"; id: string; text: string; priority: number; tMs: number }
  | { type: "summary"; suppressedCues: Record<string, number> };

export interface FrameOutput {
  phase: Phase;
  state: CounterState;
  /** 준비 자세 기준 이동량(필터 후). 모르면 null */
  d: number | null;
  target: number | null;
  /** 이 프레임에서 보이지 않는 필수 관절 */
  missing: Joint[];
  /** 횟수 신호를 잰 쪽(목표 호를 그릴 관절). 모르면 null */
  side: Side | null;
  events: SessionEvent[];
}

export interface ExerciseSession {
  readonly definition: ExerciseDefinition;
  readonly phase: Phase;
  readonly target: number | null;
  push(frame: PoseFrame): FrameOutput;
  /** 세트를 끝낸다. 진행 중인 반복을 정리하고 요약을 돌려준다. */
  finish(tMs: number): SessionEvent[];
  /** 목표 변경. 올리려면 confirmedIncrease가 필요하다. 바뀐 목표(기준 측정 전에는 null)를 돌려준다. */
  setTarget(value: number, o: { confirmedIncrease: boolean }): number | null;
}

interface RuleState {
  since: number | null;
  offered: boolean;
}

class Session implements ExerciseSession {
  readonly definition: ExerciseDefinition;
  private _phase: Phase = "ready_hold";
  private _target: number | null = null;
  private readonly spec: MeasureSpec;
  private readonly refs: MeasureRefs = { fixedSide: null, legLengthPx: null, originXPx: null };
  private readonly isShift: boolean;
  private readonly sign: 1 | -1;
  private readonly filter = new OneEuroFilter();
  private lastValidMs: number | null = null;
  private readonly hold: ReadyHoldDetector;
  private counter: RepCounter | null = null;
  private theta0 = 0;
  private baseline: FrameVars = {};
  private calPeaks: number[] = [];
  private readonly queue = new CueQueue();
  private seq = 0;
  private readonly frameRules: CompiledRule[];
  private readonly repRules: CompiledRule[];
  private readonly ruleState = new Map<string, RuleState>();
  private repCues = new Set<string>();

  constructor(def: ExerciseDefinition) {
    this.definition = def;
    this.spec = {
      view: def.view,
      metric: def.signal.metric,
      side: def.signal.side,
      required: def.quality.required,
      minVisibility: def.quality.minVisibility,
    };
    this.isShift = def.signal.metric === "pelvis_shift";
    this.sign = def.signal.direction === "increase" ? 1 : -1;
    this.hold = new ReadyHoldDetector({ holdS: READY_HOLD_S, maxSpread: def.rep.readySpread, maxGapS: def.quality.maxGapS });
    this.frameRules = def.rules.filter((r) => r.scope === "frame");
    this.repRules = def.rules.filter((r) => r.scope === "rep");
    for (const r of this.frameRules) this.ruleState.set(r.id, { since: null, offered: false });
  }

  get phase(): Phase {
    return this._phase;
  }

  get target(): number | null {
    return this._target;
  }

  setTarget(value: number, o: { confirmedIncrease: boolean }): number | null {
    if (this._target === null) return null;
    this._target = adjustTarget(this._target, value, {
      confirmedIncrease: o.confirmedIncrease,
      min: this.definition.rep.start + this.definition.rep.hysteresis,
    });
    return this._target;
  }

  private measure(frame: PoseFrame): FrameMeasure {
    let m = measureFrame(frame, this.spec, this.refs);
    if (this.isShift && this._phase === "ready_hold") {
      // 준비 자세를 재는 동안의 임시 기준 위치. 가려지면 다시 잡는다.
      if (!m.ok) this.refs.originXPx = null;
      else if (this.refs.originXPx === null && m.hipMidXPx !== undefined) {
        this.refs.originXPx = m.hipMidXPx;
        this.filter.reset();
        m = measureFrame(frame, this.spec, this.refs);
      }
    }
    return m;
  }

  push(frame: PoseFrame): FrameOutput {
    const t = frame.tMs;
    const m = this.measure(frame);
    const events: SessionEvent[] = [];

    let filtered: number | null = null;
    if (m.ok && m.primary !== null) {
      if (this.lastValidMs !== null && t - this.lastValidMs > this.definition.quality.maxGapS * 1000) this.filter.reset();
      filtered = this.filter.filter(m.primary, t / 1000);
      this.lastValidMs = t;
    }

    let d: number | null = null;
    if (this._phase === "ready_hold") {
      const res = this.hold.push(t, filtered, { ...m.vars, _leg: m.legLengthPx, _hipx: m.hipMidXPx });
      if (res) this.onBaseline(res.theta0, res.baseline, m.side, t, events);
    } else {
      d = this.progress(filtered);
      const counter = this.counter as RepCounter;
      const vars = this.frameEnv(m.vars, filtered);
      const counterEvents = counter.push({ tMs: t, d, missing: m.missing });
      if (this._phase === "running" && counter.state === "moving") this.checkFrameRules(vars, t);
      else this.resetFrameRules();
      for (const ev of counterEvents) this.onCounterEvent(ev, t, events);
    }

    const cue = this.queue.poll(t);
    if (cue) events.push({ type: "cue", id: cue.id, text: cue.text, priority: cue.priority, tMs: t });

    return {
      phase: this._phase,
      state: this.counter?.state ?? "ready",
      d,
      target: this._target,
      missing: m.missing,
      side: m.side,
      events,
    };
  }

  finish(tMs: number): SessionEvent[] {
    const events: SessionEvent[] = [];
    for (const ev of this.counter?.finish(tMs) ?? []) this.onCounterEvent(ev, tMs, events);
    events.push({ type: "summary", suppressedCues: Object.fromEntries(this.queue.suppressed) });
    return events;
  }

  private onBaseline(theta0: number, all: Record<string, number>, side: Side | null, t: number, events: SessionEvent[]) {
    const baseline: FrameVars = {};
    for (const k of FRAME_VARIABLES) if (all[k] !== undefined) baseline[k] = all[k];
    this.baseline = baseline;
    this.theta0 = theta0;
    if (this.spec.side === "nearest") this.refs.fixedSide = side;
    if (this.isShift) {
      // 기준 위치와 다리 길이를 준비 자세의 중앙값으로 고정한다. 이후 신호는 준비 자세에서 0이다.
      this.refs.originXPx = all._hipx ?? this.refs.originXPx ?? null;
      this.refs.legLengthPx = all._leg ?? null;
      this.theta0 = 0;
      this.filter.reset();
    }
    const rep = this.definition.rep;
    this.counter = new RepCounter({
      start: rep.start,
      hysteresis: rep.hysteresis,
      minDurationS: rep.minDurationS,
      maxDurationS: rep.maxDurationS,
      maxGapS: this.definition.quality.maxGapS,
      readyHoldS: RECOVER_HOLD_S,
    });
    this._phase = "calibrating";
    events.push({ type: "baseline", theta0, baseline, side: this.refs.fixedSide, tMs: t });
    events.push({ type: "phase", phase: "calibrating", tMs: t });
  }

  /** 준비 자세 기준 이동량 d = s·(θ − θ0). 옆 런지는 좌우 어느 쪽이든 같게 센다. */
  private progress(filtered: number | null): number | null {
    if (filtered === null) return null;
    return this.isShift ? Math.abs(filtered) : this.sign * (filtered - this.theta0);
  }

  private frameEnv(vars: FrameVars, filtered: number | null): Env {
    const env: Record<string, number | undefined> = { ...vars, target: this._target ?? undefined };
    if (this.isShift && filtered !== null) env.pelvis_shift_ratio = Math.abs(filtered);
    for (const [k, v] of Object.entries(this.baseline)) env[`baseline.${k}`] = v;
    return env;
  }

  private checkFrameRules(env: Env, t: number) {
    for (const rule of this.frameRules) {
      const st = this.ruleState.get(rule.id) as RuleState;
      if (rule.expr.evaluate(env) !== true) {
        st.since = null;
        st.offered = false;
        continue;
      }
      st.since ??= t;
      if (!st.offered && t - st.since >= rule.holdS * 1000) {
        st.offered = true;
        this.offer(rule, t);
      }
    }
  }

  private resetFrameRules() {
    for (const st of this.ruleState.values()) {
      st.since = null;
      st.offered = false;
    }
  }

  private offer(rule: CompiledRule, t: number) {
    this.repCues.add(rule.id);
    this.queue.offer({ id: rule.id, text: rule.cue, priority: rule.priority, tMs: t });
  }

  private onCounterEvent(ev: CounterEvent, t: number, events: SessionEvent[]) {
    switch (ev.type) {
      case "invalid":
        events.push({ type: "occluded", missing: ev.missing, tMs: ev.atMs });
        return;
      case "unmeasured":
        this.repCues = new Set();
        events.push({ type: "rep_unmeasured", reason: ev.reason, missing: ev.missing, startMs: ev.startMs, endMs: ev.endMs });
        return;
      case "ignored":
        this.repCues = new Set();
        if (this._phase === "running") {
          events.push({ type: "rep_ignored", reason: "too_short", peak: ev.peak, durationMs: ev.durationMs, tMs: t });
        }
        return;
      case "rep":
        if (this._phase === "calibrating") this.onCalibrationRep(ev.peak, t, events);
        else this.onRep(ev, t, events);
        return;
    }
  }

  private onCalibrationRep(peak: number, t: number, events: SessionEvent[]) {
    this.calPeaks.push(peak);
    events.push({ type: "calibration_rep", n: this.calPeaks.length, of: CALIBRATION_REPS, peak, tMs: t });
    if (this.calPeaks.length < CALIBRATION_REPS) return;
    const peaks = this.calPeaks;
    this.calPeaks = [];
    const res = computeCalibration(peaks, { maxSpread: this.definition.rep.calibrationSpread });
    if (!res.ok) {
      events.push({ type: "recalibrate", reason: "inconsistent", spread: res.spread, peaks, tMs: t });
      return;
    }
    this._target = res.target;
    this._phase = "running";
    events.push({ type: "calibrated", dCal: res.dCal, target: res.target, peaks, tMs: t });
    events.push({ type: "phase", phase: "running", tMs: t });
  }

  private onRep(ev: Extract<CounterEvent, { type: "rep" }>, t: number, events: SessionEvent[]) {
    const target = this._target as number;
    const result = classifyRep(ev.peak, target, this.definition.rep);
    if (result === "shallow") {
      this.repCues = new Set();
      events.push({ type: "rep_ignored", reason: "shallow", peak: ev.peak, durationMs: ev.durationMs, tMs: t });
      return;
    }
    const env: Env = {
      ...Object.fromEntries(Object.entries(this.baseline).map(([k, v]) => [`baseline.${k}`, v])),
      peak: ev.peak,
      rep_duration_s: ev.durationMs / 1000,
      target,
    };
    for (const rule of this.repRules) if (rule.expr.evaluate(env) === true) this.offer(rule, t);
    this.seq += 1;
    events.push({
      type: "rep",
      seq: this.seq,
      result,
      peak: ev.peak,
      target,
      startMs: ev.startMs,
      endMs: ev.endMs,
      durationMs: ev.durationMs,
      quality: ev.quality,
      cues: [...this.repCues],
    });
    this.repCues = new Set();
  }
}

export function createExerciseSession(def: ExerciseDefinition): ExerciseSession {
  return new Session(def);
}
