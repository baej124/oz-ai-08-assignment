// 횟수 상태 머신 (SPEC 7.3).
// 입력은 방향을 반영한 이동량 d = s·(θ − θ0)이다. 그래서 늘어나는 운동과 줄어드는 운동을 같은 코드로 센다.
//
//   준비 ──(d > 시작값 + 이력 구간)──▶ 움직임 ──(d < 시작값)──▶ 준비 (반복 1회 판정)
//                                     │
//                     가림 0.5초 초과 / 10초 초과
//                                     ▼
//                                    무효 ──(준비 자세 1초 유지)──▶ 준비 ("측정 못 함" 기록)
//
// 시작·끝 시각은 시작값을 지나는 순간을 앞뒤 프레임으로 보간해 구한다. 초당 프레임이 달라도 시간이 같게 나온다.
import type { Joint } from "./types";

export interface CounterConfig {
  start: number;
  hysteresis: number;
  minDurationS: number;
  maxDurationS: number;
  /** 이 시간을 넘게 측정하지 못하면 그 반복은 측정 못 함 */
  maxGapS: number;
  /** 무효 상태에서 돌아가려면 준비 자세를 유지해야 하는 시간 */
  readyHoldS: number;
}

export interface CounterSample {
  tMs: number;
  /** 측정하지 못한 프레임은 null */
  d: number | null;
  missing?: readonly Joint[];
}

export type UnmeasuredReason = "occluded" | "timeout" | "incomplete";

export type CounterEvent =
  | { type: "rep"; startMs: number; endMs: number; durationMs: number; peak: number; peakMs: number; quality: number }
  | { type: "ignored"; reason: "too_short"; startMs: number; endMs: number; durationMs: number; peak: number }
  | { type: "invalid"; reason: "occluded" | "timeout"; atMs: number; missing: Joint[] }
  | { type: "unmeasured"; reason: UnmeasuredReason; startMs: number; endMs: number; missing: Joint[] };

export type CounterState = "ready" | "moving" | "invalid";

interface ValidPoint {
  tMs: number;
  d: number;
}

export class RepCounter {
  private readonly cfg: CounterConfig;
  private _state: CounterState = "ready";
  private prev: ValidPoint | null = null;
  /** 준비 상태에서 시작값을 넘은 시각 */
  private aboveStartMs: number | null = null;
  private repStartMs = 0;
  private peak = 0;
  private peakMs = 0;
  private framesTotal = 0;
  private framesValid = 0;
  private missing = new Set<Joint>();
  private invalidReason: "occluded" | "timeout" = "occluded";
  private readySinceMs: number | null = null;

  constructor(cfg: CounterConfig) {
    this.cfg = { ...cfg };
  }

  get state(): CounterState {
    return this._state;
  }

  push(s: CounterSample): CounterEvent[] {
    switch (this._state) {
      case "ready":
        return this.onReady(s);
      case "moving":
        return this.onMoving(s);
      case "invalid":
        return this.onInvalid(s);
    }
  }

  /** 세트를 끝낼 때 진행 중인 반복을 정리한다. */
  finish(tMs: number): CounterEvent[] {
    if (this._state === "ready") return [];
    const reason: UnmeasuredReason = this._state === "moving" ? "incomplete" : this.invalidReason;
    const ev: CounterEvent = { type: "unmeasured", reason, startMs: this.repStartMs, endMs: tMs, missing: [...this.missing] };
    this.toReady();
    return [ev];
  }

  private crossingMs(cur: ValidPoint): number {
    const p = this.prev;
    if (!p || p.d === cur.d) return cur.tMs;
    const u = (this.cfg.start - p.d) / (cur.d - p.d);
    return u >= 0 && u <= 1 ? p.tMs + u * (cur.tMs - p.tMs) : cur.tMs;
  }

  private gapTooLong(tMs: number): boolean {
    return this.prev !== null && tMs - this.prev.tMs > this.cfg.maxGapS * 1000;
  }

  private onReady(s: CounterSample): CounterEvent[] {
    if (s.d === null) return [];
    const cur = { tMs: s.tMs, d: s.d };
    if (cur.d < this.cfg.start || this.gapTooLong(s.tMs)) {
      this.aboveStartMs = cur.d < this.cfg.start ? null : cur.tMs;
    } else if (this.aboveStartMs === null) {
      this.aboveStartMs = this.crossingMs(cur);
    }
    if (cur.d > this.cfg.start + this.cfg.hysteresis) {
      this._state = "moving";
      this.repStartMs = this.aboveStartMs ?? cur.tMs;
      this.peak = cur.d;
      this.peakMs = cur.tMs;
      this.framesTotal = 1;
      this.framesValid = 1;
      this.missing = new Set();
    }
    this.prev = cur;
    return [];
  }

  private onMoving(s: CounterSample): CounterEvent[] {
    this.framesTotal += 1;
    if (s.d === null || this.gapTooLong(s.tMs)) {
      for (const j of s.missing ?? []) this.missing.add(j);
      if (this.gapTooLong(s.tMs)) return this.toInvalid("occluded", s.tMs);
      if (s.tMs - this.repStartMs > this.cfg.maxDurationS * 1000) return this.toInvalid("timeout", s.tMs);
      return [];
    }
    const cur = { tMs: s.tMs, d: s.d };
    this.framesValid += 1;
    if (cur.d > this.peak) {
      this.peak = cur.d;
      this.peakMs = cur.tMs;
    }
    if (cur.d < this.cfg.start) {
      const endMs = this.crossingMs(cur);
      const durationMs = endMs - this.repStartMs;
      const ev: CounterEvent =
        durationMs >= this.cfg.minDurationS * 1000
          ? {
              type: "rep",
              startMs: this.repStartMs,
              endMs,
              durationMs,
              peak: this.peak,
              peakMs: this.peakMs,
              quality: this.framesValid / this.framesTotal,
            }
          : { type: "ignored", reason: "too_short", startMs: this.repStartMs, endMs, durationMs, peak: this.peak };
      this.toReady();
      this.prev = cur;
      return [ev];
    }
    this.prev = cur;
    if (cur.tMs - this.repStartMs > this.cfg.maxDurationS * 1000) return this.toInvalid("timeout", cur.tMs);
    return [];
  }

  private onInvalid(s: CounterSample): CounterEvent[] {
    if (s.d === null || s.d >= this.cfg.start || this.gapTooLong(s.tMs)) {
      this.readySinceMs = s.d !== null && s.d < this.cfg.start ? s.tMs : null;
      if (s.d !== null) this.prev = { tMs: s.tMs, d: s.d };
      return [];
    }
    this.prev = { tMs: s.tMs, d: s.d };
    this.readySinceMs ??= s.tMs;
    if (s.tMs - this.readySinceMs < this.cfg.readyHoldS * 1000) return [];
    const ev: CounterEvent = {
      type: "unmeasured",
      reason: this.invalidReason,
      startMs: this.repStartMs,
      endMs: s.tMs,
      missing: [...this.missing],
    };
    this.toReady();
    return [ev];
  }

  private toInvalid(reason: "occluded" | "timeout", tMs: number): CounterEvent[] {
    this._state = "invalid";
    this.invalidReason = reason;
    this.readySinceMs = null;
    return [{ type: "invalid", reason, atMs: tMs, missing: [...this.missing] }];
  }

  private toReady(): void {
    this._state = "ready";
    this.aboveStartMs = null;
    this.readySinceMs = null;
  }
}
