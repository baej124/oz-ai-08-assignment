// 안내 대기열(SPEC 7.5).
// - 한 번에 하나, minIntervalMs 이상 간격
// - 우선순위 숫자가 작을수록 먼저 (안전 > 자세 > 속도 > 격려)
// - 같은 안내를 연속으로 maxConsecutive번 넘게 하지 않는다. 막힌 횟수는 결과 화면에서 설명하도록 센다.
// - 오래 기다린 안내는 상황이 지났으므로 버린다.

export interface CueCandidate {
  id: string;
  text: string;
  priority: number;
  tMs: number;
}

export interface CueQueueOptions {
  minIntervalMs: number;
  maxConsecutive: number;
  pendingTtlMs: number;
}

export const CUE_DEFAULTS: Readonly<CueQueueOptions> = Object.freeze({
  minIntervalMs: 4000,
  maxConsecutive: 2,
  pendingTtlMs: 4000,
});

export class CueQueue {
  private readonly o: CueQueueOptions;
  private _pending: CueCandidate | null = null;
  private lastDeliveredMs: number | null = null;
  readonly delivered: CueCandidate[] = [];
  readonly suppressed = new Map<string, number>();

  constructor(options: Partial<CueQueueOptions> = {}) {
    this.o = { ...CUE_DEFAULTS, ...options };
  }

  get pending(): CueCandidate | null {
    return this._pending;
  }

  private blockedByRepeat(id: string): boolean {
    const recent = this.delivered.slice(-this.o.maxConsecutive);
    return recent.length === this.o.maxConsecutive && recent.every((c) => c.id === id);
  }

  offer(c: CueCandidate): void {
    if (this.blockedByRepeat(c.id)) {
      this.suppressed.set(c.id, (this.suppressed.get(c.id) ?? 0) + 1);
      return;
    }
    if (!this._pending || c.priority <= this._pending.priority) this._pending = c;
  }

  /** 지금 말할 안내. 없으면 null */
  poll(tMs: number): CueCandidate | null {
    const p = this._pending;
    if (!p) return null;
    if (tMs - p.tMs > this.o.pendingTtlMs) {
      this._pending = null;
      return null;
    }
    if (this.lastDeliveredMs !== null && tMs - this.lastDeliveredMs < this.o.minIntervalMs) return null;
    this._pending = null;
    this.lastDeliveredMs = tMs;
    this.delivered.push(p);
    return p;
  }
}
