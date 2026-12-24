// 운동 화면의 흐름: 카메라 준비 확인(DESIGN 7.2) → 측정 엔진(준비 자세 → 기준 측정 → 운동) → 화면·음성.
// 화면 그리기와 카메라는 모른다. 자세 추정 결과를 받아 화면에 보일 상태를 돌려준다.
import type { ExerciseDefinition } from "../../../engine/definition";
import type { CounterState } from "../../../engine/repCounter";
import { createExerciseSession, type ExerciseSession, type Phase, type SessionEvent } from "../../../engine/session";
import type { Joint, Landmark, Side } from "../../../engine/types";
import { evaluateCamera, ReadinessTracker, type CameraCheckResult } from "../../../pose/cameraCheck";
import type { SpeechKind } from "../../../voice/voiceCoach";
import { ArcTracker, type ArcModel } from "./arc";
import { missingMessage, STAGE_TEXT } from "./labels";

/** 안내문이 화면에 남는 시간(DESIGN 7.3) */
export const CUE_SHOW_MS = 4000;

export interface VoiceOut {
  say(kind: SpeechKind, text: string): void;
  reach(): void;
  setComplete(): void;
}

export interface PoseInput {
  tMs: number;
  width: number;
  height: number;
  poses: readonly (readonly Landmark[])[];
  /** 평균 밝기 0~255. 모르면 null */
  luma: number | null;
}

export interface StageView {
  stage: "check" | "workout";
  check: CameraCheckResult | null;
  /** 준비 확인을 통과한 채로 이어진 시간(ms) */
  okForMs: number;
  phase: Phase | null;
  state: CounterState | null;
  d: number | null;
  target: number | null;
  missing: Joint[];
  side: Side | null;
  /** 큰 숫자 */
  count: string;
  countCaption: string | null;
  cue: string | null;
  alert: string | null;
  arc: ArcModel | null;
  landmarks: readonly Landmark[] | null;
  reps: { full: number; partial: number; unmeasured: number };
  setDone: boolean;
  events: SessionEvent[];
}

export class WorkoutController {
  private readonly readiness = new ReadinessTracker();
  private session: ExerciseSession | null = null;
  private arc: ArcTracker;
  private cue: { text: string; until: number } | null = null;
  private occlusion: string | null = null;
  private calibration: { n: number; of: number } | null = null;
  private reps = { full: 0, partial: 0, unmeasured: 0 };
  private setDone = false;
  private initialTarget: number | null = null;

  constructor(
    private readonly def: ExerciseDefinition,
    private readonly voice: VoiceOut,
    private readonly totalReps: number,
  ) {
    this.arc = new ArcTracker(def.rep.unit, def.rep.fullTolerance);
  }

  get counted(): number {
    return this.reps.full + this.reps.partial;
  }

  private showCue(text: string, tMs: number, kind: SpeechKind): void {
    this.cue = { text, until: tMs + CUE_SHOW_MS };
    this.voice.say(kind, text);
  }

  push(i: PoseInput): StageView {
    const landmarks = i.poses[0] ?? null;
    const base = {
      missing: [] as Joint[],
      side: null,
      landmarks,
      reps: { ...this.reps },
      setDone: this.setDone,
    };

    if (!this.session) {
      const r = evaluateCamera({ poses: i.poses, width: i.width, height: i.height, luma: i.luma, view: this.def.view });
      const t = this.readiness.push(i.tMs, r);
      if (t.changed) this.voice.say("info", t.shown.message);
      if (t.ready) this.session = createExerciseSession(this.def);
      return {
        ...base,
        stage: "check",
        check: t.shown,
        okForMs: t.okForMs,
        phase: null,
        state: null,
        d: null,
        target: null,
        count: "",
        countCaption: null,
        cue: null,
        alert: null,
        arc: null,
        events: [],
      };
    }

    const out = this.session.push({ tMs: i.tMs, width: i.width, height: i.height, landmarks });
    for (const e of out.events) this.onEvent(e);
    const occludedNow = out.events.some((e) => e.type === "occluded");
    if (out.missing.length === 0) this.occlusion = null;
    else if (out.state === "invalid" || occludedNow) {
      this.occlusion = landmarks === null ? STAGE_TEXT.away : missingMessage(out.missing);
    }
    // 가림을 알리는 말: 사람이 화면을 벗어났으면 "돌아오면 이어서", 아니면 가려진 부위(DESIGN 7.3)
    if (occludedNow && this.occlusion) this.voice.say("info", this.occlusion);
    if (this.cue && i.tMs >= this.cue.until) this.cue = null;

    const { model, justReached } = this.arc.push({
      tMs: i.tMs,
      phase: out.phase,
      state: out.state,
      d: out.d,
      target: out.target,
      events: out.events,
    });
    if (justReached) this.voice.reach();

    let count: string;
    let countCaption: string | null;
    if (out.phase === "calibrating") {
      count = this.calibration ? `${this.calibration.n}/${this.calibration.of}` : "0/3";
      countCaption = null;
    } else if (out.phase === "ready_hold" && this.counted === 0) {
      count = "–";
      countCaption = null;
    } else {
      count = String(this.counted);
      countCaption = STAGE_TEXT.countOf(this.totalReps);
    }

    return {
      ...base,
      stage: "workout",
      check: null,
      okForMs: 0,
      phase: out.phase,
      state: out.state,
      d: out.d,
      target: out.target,
      missing: out.missing,
      side: out.side,
      count,
      countCaption,
      cue: this.cue?.text ?? (out.phase === "ready_hold" && this.counted === 0 ? STAGE_TEXT.readyHold : null),
      alert: this.occlusion,
      arc: model,
      reps: { ...this.reps },
      setDone: this.setDone,
      events: out.events,
    };
  }

  private onEvent(e: SessionEvent): void {
    switch (e.type) {
      case "phase":
        if (e.phase === "calibrating") {
          this.calibration = { n: 0, of: 3 };
          this.showCue(STAGE_TEXT.calibrate, e.tMs, "info");
        }
        break;
      case "calibrated":
        this.initialTarget = e.target;
        break;
      case "calibration_rep":
        this.calibration = { n: e.n, of: e.of };
        this.voice.say("count", `${e.n}`);
        break;
      case "recalibrate":
        this.calibration = { n: 0, of: 3 };
        this.showCue(STAGE_TEXT.recalibrate, e.tMs, "info");
        break;
      case "rep":
        if (e.result === "full") this.reps.full++;
        else this.reps.partial++;
        this.voice.say("count", String(this.counted));
        if (!this.setDone && this.counted >= this.totalReps) {
          this.setDone = true;
          this.voice.setComplete();
        }
        break;
      case "rep_unmeasured":
        this.reps.unmeasured++;
        break;
      case "cue":
        this.showCue(e.text, e.tMs, "cue");
        break;
      default:
        break;
    }
  }

  /** 다음 세트를 시작한다. 같은 운동이면 기준 측정과 목표를 그대로 쓴다. */
  startNextSet(): void {
    this.reps = { full: 0, partial: 0, unmeasured: 0 };
    this.setDone = false;
    this.cue = null;
  }

  /** 지금 목표(기준 측정 전에는 null) */
  get target(): number | null {
    return this.session?.target ?? null;
  }

  /** 기준 측정으로 정한 처음 목표 */
  get calibratedTarget(): number | null {
    return this.initialTarget;
  }

  /** 회원이 목표를 낮춘다(SPEC 7.4: 낮추기는 언제든, 올리기는 직접 고를 때만). */
  lowerTarget(fraction = 0.9): number | null {
    const t = this.session?.target;
    if (!this.session || t == null) return null;
    return this.session.setTarget(t * fraction, { confirmedIncrease: false });
  }

  /** 회원이 직접 골라 처음 목표로 되돌린다. 시스템이 스스로 올리지 않는다. */
  restoreTarget(): number | null {
    if (!this.session || this.initialTarget === null) return null;
    return this.session.setTarget(this.initialTarget, { confirmedIncrease: true });
  }

  /** 세트를 끝낸다(중지 버튼 등). */
  finish(tMs: number): SessionEvent[] {
    return this.session?.finish(tMs) ?? [];
  }
}
