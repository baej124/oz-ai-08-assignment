// 영상 위 그리기: 목표 호와 (선택) 뼈대 선. 밝은 배경에서도 보이도록 --stage 색 외곽선 3 px을 두른다(DESIGN 3장).
// 색만으로 뜻을 전하지 않는다: 도달은 띠 채움, 부분은 빈 띠, 측정 못 함은 점선.
import type { Landmark } from "../../../engine/types";
import { fractionToAngle, type Anchor, type ArcModel } from "./arc";

export const STAGE_COLORS = {
  stage: "#16302B",
  text: "#F2F7F5",
  muted: "#A9C0B8",
  reach: "#9BE0C5",
  adjust: "#FFC266",
  stop: "#FF9C94",
} as const;

const BONES: readonly [number, number][] = [
  [11, 12], [11, 23], [12, 24], [23, 24],
  [23, 25], [25, 27], [24, 26], [26, 28],
  [27, 31], [28, 32], [11, 13], [13, 15], [12, 14], [14, 16],
];

function strokeOutlined(ctx: CanvasRenderingContext2D, draw: () => void, color: string, width: number, dash: number[] = []) {
  ctx.setLineDash(dash);
  ctx.lineCap = "round";
  ctx.strokeStyle = STAGE_COLORS.stage;
  ctx.lineWidth = width + 6;
  ctx.beginPath();
  draw();
  ctx.stroke();
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  draw();
  ctx.stroke();
  ctx.setLineDash([]);
}

export interface OverlayInput {
  model: ArcModel;
  anchor: Anchor | null;
  /** 띠 채움 진행(0~1). 움직임 줄이기 설정이면 바로 1 */
  fillProgress: number;
  skeleton: readonly Landmark[] | null;
  mirrored: boolean;
}

export function drawOverlay(ctx: CanvasRenderingContext2D, w: number, h: number, o: OverlayInput): void {
  ctx.clearRect(0, 0, w, h);

  if (o.skeleton) {
    const p = (i: number) => {
      const l = o.skeleton?.[i];
      return l && (l.visibility ?? 1) >= 0.5 ? { x: (o.mirrored ? 1 - l.x : l.x) * w, y: l.y * h } : null;
    };
    for (const [a, b] of BONES) {
      const pa = p(a);
      const pb = p(b);
      if (!pa || !pb) continue;
      strokeOutlined(ctx, () => {
        ctx.moveTo(pa.x, pa.y);
        ctx.lineTo(pb.x, pb.y);
      }, STAGE_COLORS.muted, 4);
    }
  }

  const a = o.anchor;
  if (!a) return;
  const { model } = o;
  const r = a.radius;
  const unmeasured = model.state === "unmeasured";

  // 목표 띠: 옅은 띠, 도달하면 채움
  if (model.bandStart !== null) {
    const start = fractionToAngle(model.bandStart);
    const end = fractionToAngle(1);
    ctx.save();
    ctx.globalAlpha = 0.35;
    strokeOutlined(ctx, () => ctx.arc(a.x, a.y, r, start, end), STAGE_COLORS.reach, 22, unmeasured ? [6, 10] : []);
    ctx.restore();
    if (model.filled && !unmeasured) {
      const fillEnd = start + (end - start) * Math.min(1, Math.max(0, o.fillProgress));
      strokeOutlined(ctx, () => ctx.arc(a.x, a.y, r, start, fillEnd), STAGE_COLORS.reach, 22);
    }
  }

  // 지금 이동량: 굵은 선
  const color = unmeasured ? STAGE_COLORS.muted : STAGE_COLORS.reach;
  strokeOutlined(
    ctx,
    () => ctx.arc(a.x, a.y, r - 26, fractionToAngle(0), fractionToAngle(model.fraction)),
    color,
    10,
    unmeasured ? [4, 10] : [],
  );
  // 중심점
  ctx.fillStyle = STAGE_COLORS.stage;
  ctx.beginPath();
  ctx.arc(a.x, a.y, 9, 0, 2 * Math.PI);
  ctx.fill();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(a.x, a.y, 6, 0, 2 * Math.PI);
  ctx.fill();
}
