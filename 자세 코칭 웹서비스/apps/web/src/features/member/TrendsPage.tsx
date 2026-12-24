// 추이(DESIGN 7.5, SPEC 7.6). 세션마다 점 하나, 세로축은 움직임 범위.
// 오차 범위 안의 차이는 "비슷해요", 엔진·운동 정의가 바뀐 날은 세로 점선을 긋고 바로 비교하지 않는다.
// 차트와 같은 내용의 표를 함께 둔다(DESIGN 11장).
import { useId, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { TrendPoint } from "../../api/client";
import { useTrends } from "../../api/queries";
import { EXERCISES } from "../../exercises";
import { Empty, ErrorState, Loading, MedicalNotice } from "../../ui/ui";
import { CHANGE_TEXT, formatPeak } from "./summary";

const EMPTY_TEXT = "아직 기록이 없어요. 첫 운동을 마치면 여기에서 볼 수 있어요.";

function dateLabel(iso: string): string {
  return new Date(iso).toLocaleDateString("ko-KR", { month: "numeric", day: "numeric" });
}

function dateTimeLabel(iso: string): string {
  return new Date(iso).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" });
}

interface Row {
  key: string;
  date: string;
  value: number | null;
  band: [number, number] | null;
  p: TrendPoint;
}

function ChartTip({ active, payload }: { active?: boolean; payload?: readonly { payload?: Row }[] }) {
  const row = active ? payload?.[0]?.payload : undefined;
  if (!row) return null;
  return (
    <div className="chart-tip">
      <p>{new Date(row.p.started_at).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" })}</p>
      <p>움직임 범위 {formatPeak(row.p.value ?? null, row.p.unit === "ratio" ? "ratio" : "deg")}(추정)</p>
      <p>{CHANGE_TEXT[row.p.change]}</p>
    </div>
  );
}

function TrendChart({ rows, unit, mdc }: { rows: Row[]; unit: "deg" | "ratio"; mdc: number | null }) {
  const fmt = (v: number) => (unit === "deg" ? `${Math.round(v)}°` : `${Math.round(v * 100)}%`);
  return (
    // 차트는 아래 표와 같은 내용을 그림으로 보여 줄 뿐이라 낭독기와 키보드에서 숨긴다(표가 대신한다).
    // Recharts 3은 기본으로 svg에 포커스를 주므로(accessibilityLayer) 꺼야 숨긴 구역에 포커스가 생기지 않는다.
    <div className="chart" aria-hidden="true">
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart data={rows} margin={{ top: 16, right: 16, bottom: 8, left: 0 }} accessibilityLayer={false}>
          <CartesianGrid vertical={false} stroke="var(--rule)" strokeDasharray="0" />
          <XAxis dataKey="key" tickFormatter={(k: string) => rows.find((r) => r.key === k)?.date ?? ""} tick={{ fill: "var(--ink-muted)", fontSize: 14 }} stroke="var(--field)" />
          <YAxis tickFormatter={fmt} width={48} tick={{ fill: "var(--ink-muted)", fontSize: 14 }} stroke="var(--field)" domain={["auto", "auto"]} />
          {mdc !== null && <Area dataKey="band" stroke="none" fill="var(--mat)" fillOpacity={1} isAnimationActive={false} connectNulls={false} />}
          {rows
            .filter((r) => r.p.break_before)
            .map((r) => (
              <ReferenceLine key={r.key} x={r.key} stroke="var(--ink-muted)" strokeDasharray="4 4" strokeWidth={2} />
            ))}
          <Line
            dataKey="value"
            stroke="var(--plum)"
            strokeWidth={2}
            dot={{ r: 5, fill: "var(--plum)", stroke: "var(--paper)", strokeWidth: 2 }}
            activeDot={{ r: 7, fill: "var(--plum)", stroke: "var(--paper)", strokeWidth: 2 }}
            connectNulls={false}
            isAnimationActive={false}
          />
          <Tooltip content={<ChartTip />} cursor={{ stroke: "var(--field)" }} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

export function TrendsPage() {
  const trends = useTrends(null);
  const [picked, setPicked] = useState<string | null>(null);
  const selectId = useId();

  if (trends.isPending) return <Loading />;
  if (trends.isError) return <ErrorState error={trends.error} onRetry={() => void trends.refetch()} />;

  const points = trends.data.points;
  const ids = [...new Set(points.map((p) => p.exercise_id))];
  if (ids.length === 0) {
    return (
      <>
        <h1>추이</h1>
        <Empty>
          <p>{EMPTY_TEXT}</p>
        </Empty>
      </>
    );
  }
  const exercise = picked && ids.includes(picked) ? picked : (ids[0] as string);
  const mine = points.filter((p) => p.exercise_id === exercise);
  const unit = mine[0]?.unit === "ratio" ? "ratio" : "deg";
  const mdcRaw: unknown = (trends.data.mdc as Record<string, unknown>)[unit];
  const mdc = typeof mdcRaw === "number" ? mdcRaw : null;
  const rows: Row[] = mine.map((p) => {
    const value = p.value ?? null;
    return {
      key: p.session_id,
      date: dateLabel(p.started_at),
      value,
      band: mdc !== null && value !== null ? [value - mdc, value + mdc] : null,
      p,
    };
  });
  const name = (id: string) => EXERCISES.get(id)?.name ?? id;
  const last = mine[mine.length - 1];

  return (
    <>
      <h1>추이</h1>
      <div className="filters">
        <label htmlFor={selectId}>운동</label>
        <select id={selectId} value={exercise} onChange={(e) => setPicked(e.target.value)}>
          {ids.map((id) => (
            <option key={id} value={id}>
              {name(id)}
            </option>
          ))}
        </select>
      </div>

      {last && (
        <p className="trend-headline">
          지난번과 비교하면 <strong>{CHANGE_TEXT[last.change]}</strong>
        </p>
      )}

      <TrendChart rows={rows} unit={unit} mdc={mdc} />
      <ul className="chart-notes">
        <li>점 하나가 운동 한 번이에요. 세로축은 반복마다 잰 움직임 범위의 가운데값이에요.</li>
        {mdc !== null && <li>옅은 띠는 측정 오차 범위(±{mdc}°)예요. 이 안의 차이는 비슷한 것으로 봐요.</li>}
        {mdc === null && <li>이 운동은 오차 범위를 아직 정하지 못해 변화를 비교하지 않아요.</li>}
        {rows.some((r) => r.p.break_before) && <li>세로 점선은 측정 방식이 바뀐 날이에요. 그 앞뒤는 바로 비교하지 않아요.</li>}
      </ul>

      <table className="data-table">
        <caption>{name(exercise)} 기록</caption>
        <thead>
          <tr>
            <th scope="col">날짜</th>
            <th scope="col">움직임 범위(추정)</th>
            <th scope="col">목표 도달 / 센 반복</th>
            <th scope="col">지난번과 비교</th>
          </tr>
        </thead>
        <tbody>
          {[...rows].reverse().map((r) => (
            <tr key={r.key}>
              <td data-label="날짜">
                {dateTimeLabel(r.p.started_at)}
                {r.p.break_before && <span className="tag">측정 방식 바뀜</span>}
              </td>
              <td data-label="움직임 범위">{formatPeak(r.value, unit)}</td>
              <td data-label="목표 도달 / 센 반복" className="num">
                {r.p.full} / {r.p.counted}회{r.p.unmeasured > 0 ? ` (측정 못 함 ${r.p.unmeasured}회)` : ""}
              </td>
              <td data-label="지난번과 비교">{CHANGE_TEXT[r.p.change]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <MedicalNotice />
    </>
  );
}
