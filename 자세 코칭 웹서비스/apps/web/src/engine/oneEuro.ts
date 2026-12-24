// One Euro 필터 (Casiez 외, CHI 2012). 시간은 초 단위 영상 프레임 시각을 쓴다.
// 값은 SPEC 3.2의 사전 시험에서 채택한 min_cutoff=1.0, beta=0.01이다.

export interface OneEuroParams {
  minCutoff: number;
  beta: number;
  dCutoff: number;
}

export const ONE_EURO_DEFAULTS: Readonly<OneEuroParams> = Object.freeze({ minCutoff: 1.0, beta: 0.01, dCutoff: 1.0 });

function alpha(cutoffHz: number, dtS: number): number {
  const tau = 1 / (2 * Math.PI * cutoffHz);
  return 1 / (1 + tau / dtS);
}

export class OneEuroFilter {
  private readonly p: OneEuroParams;
  private prevT: number | null = null;
  private xPrev = 0;
  private dxPrev = 0;

  constructor(params: OneEuroParams = ONE_EURO_DEFAULTS) {
    this.p = { ...params };
  }

  reset(): void {
    this.prevT = null;
  }

  filter(x: number, tS: number): number {
    if (this.prevT === null) {
      this.prevT = tS;
      this.xPrev = x;
      this.dxPrev = 0;
      return x;
    }
    const dt = tS - this.prevT;
    // 같은 시각이나 과거 시각의 프레임은 반영하지 않는다.
    if (dt <= 0) return this.xPrev;
    const dx = (x - this.xPrev) / dt;
    const edx = this.dxPrev + alpha(this.p.dCutoff, dt) * (dx - this.dxPrev);
    const cutoff = this.p.minCutoff + this.p.beta * Math.abs(edx);
    const xh = this.xPrev + alpha(cutoff, dt) * (x - this.xPrev);
    this.prevT = tS;
    this.xPrev = xh;
    this.dxPrev = edx;
    return xh;
  }
}
