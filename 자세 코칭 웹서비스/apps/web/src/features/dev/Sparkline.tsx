// 개발용: 최근 10초의 이동량 d와 목표선
import { useEffect, useRef } from "react";

export interface SparkPoint {
  tMs: number;
  d: number | null;
}

export const SPARK_WINDOW_MS = 10_000;

export function Sparkline({ points, target, start }: { points: readonly SparkPoint[]; target: number | null; start: number | null }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const c = ref.current;
    const ctx = c?.getContext("2d");
    if (!c || !ctx) return;
    const w = c.width;
    const h = c.height;
    ctx.clearRect(0, 0, w, h);
    const last = points.at(-1);
    if (!last) return;
    const t0 = last.tMs - SPARK_WINDOW_MS;
    const vals = points.map((p) => p.d ?? 0);
    const top = Math.max(1e-6, (target ?? 0) * 1.3, ...vals);
    const x = (t: number) => ((t - t0) / SPARK_WINDOW_MS) * w;
    const y = (v: number) => h - 4 - (v / top) * (h - 8);

    const line = (v: number, color: string) => {
      ctx.strokeStyle = color;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(0, y(v));
      ctx.lineTo(w, y(v));
      ctx.stroke();
      ctx.setLineDash([]);
    };
    if (target !== null) line(target, "#9BE0C5");
    if (start !== null) line(start, "#A9C0B8");

    ctx.strokeStyle = "#FFC266";
    ctx.lineWidth = 2;
    ctx.beginPath();
    let pen = false;
    for (const p of points) {
      if (p.tMs < t0) continue;
      if (p.d === null) {
        pen = false;
        continue;
      }
      if (pen) ctx.lineTo(x(p.tMs), y(p.d));
      else ctx.moveTo(x(p.tMs), y(p.d));
      pen = true;
    }
    ctx.stroke();
  }, [points, target, start]);

  return <canvas ref={ref} width={320} height={90} className="dev-spark" aria-label="최근 10초 이동량" />;
}
