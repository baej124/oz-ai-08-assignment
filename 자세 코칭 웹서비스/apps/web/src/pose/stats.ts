// 개발용 측정 화면의 수치: 초당 처리 프레임, 지연 백분위수.

/** 최근 windowMs 동안의 초당 횟수 */
export class RollingRate {
  private times: number[] = [];

  constructor(private readonly windowMs = 2000) {}

  push(tMs: number): void {
    this.times.push(tMs);
    this.trim(tMs);
  }

  rate(nowMs: number): number {
    this.trim(nowMs);
    const first = this.times[0];
    if (first === undefined || this.times.length < 2) return 0;
    const span = Math.max(nowMs - first, 1);
    return ((this.times.length - 1) * 1000) / span;
  }

  private trim(nowMs: number): void {
    while (this.times.length && (this.times[0] ?? nowMs) < nowMs - this.windowMs) this.times.shift();
  }
}

/** 최근 n개 값의 백분위수 */
export class RecentValues {
  private values: number[] = [];

  constructor(private readonly capacity = 300) {}

  push(v: number): void {
    this.values.push(v);
    if (this.values.length > this.capacity) this.values.shift();
  }

  get count(): number {
    return this.values.length;
  }

  /** p는 0~100. 값이 없으면 null */
  percentile(p: number): number | null {
    if (!this.values.length) return null;
    const s = [...this.values].sort((a, b) => a - b);
    const idx = Math.min(s.length - 1, Math.max(0, Math.ceil((p / 100) * s.length) - 1));
    return s[idx] ?? null;
  }
}

/**
 * 추론은 한 번에 하나만. 처리 중에 들어온 프레임은 보내지 않고 버린다(SPEC 7.1).
 * 다음 프레임 콜백이 오면 그때의 최신 프레임을 보낸다.
 */
export class BusyGate {
  private busy = false;
  sent = 0;
  dropped = 0;

  tryAcquire(): boolean {
    if (this.busy) {
      this.dropped += 1;
      return false;
    }
    this.busy = true;
    this.sent += 1;
    return true;
  }

  release(): void {
    this.busy = false;
  }

  get isBusy(): boolean {
    return this.busy;
  }
}
