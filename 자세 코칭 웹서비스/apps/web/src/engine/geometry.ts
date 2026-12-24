// 2D 기하 계산. 입력은 픽셀 좌표다. 정규화 좌표는 toPixels로 먼저 바꾼다(SPEC 7.2).

export interface Point {
  readonly x: number;
  readonly y: number;
}

const RAD_TO_DEG = 180 / Math.PI;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** p' = (x·W, y·H). 가로·세로가 각각 0~1로 정규화된 좌표를 픽셀로 바꾼다. */
export function toPixels(p: Point, width: number, height: number): Point {
  return { x: p.x * width, y: p.y * height };
}

/** 관절 B의 굽힘 각도. 완전히 폈을 때 0°. 뼈 길이가 0이면 null */
export function flexionDeg(a: Point, b: Point, c: Point): number | null {
  const v1x = a.x - b.x;
  const v1y = a.y - b.y;
  const v2x = c.x - b.x;
  const v2y = c.y - b.y;
  const n1 = Math.hypot(v1x, v1y);
  const n2 = Math.hypot(v2x, v2y);
  if (n1 === 0 || n2 === 0) return null;
  const cos = clamp((v1x * v2x + v1y * v2y) / (n1 * n2), -1, 1);
  return 180 - Math.acos(cos) * RAD_TO_DEG;
}

/** from→to 선과 화면 수직선(위쪽)의 각도, 0~180°. 화면 y는 아래로 증가한다. */
export function angleFromVerticalDeg(from: Point, to: Point): number | null {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const n = Math.hypot(dx, dy);
  if (n === 0) return null;
  return Math.acos(clamp(-dy / n, -1, 1)) * RAD_TO_DEG;
}

/** 두 점을 잇는 선과 화면 수평선의 각도, 방향과 무관하게 0~90° */
export function lineTiltDeg(a: Point, b: Point): number | null {
  const dx = Math.abs(b.x - a.x);
  const dy = Math.abs(b.y - a.y);
  if (dx === 0 && dy === 0) return null;
  return Math.atan2(dy, dx) * RAD_TO_DEG;
}

export function midpoint(a: Point, b: Point): Point {
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
}

export function distance(a: Point, b: Point): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}
