// 오늘의 운동(DESIGN 7.1). 주요 버튼은 하나. 배정된 운동이 없으면 회원이 직접 고른다.
import { useState } from "react";
import { useNavigate } from "react-router";
import { useProgram } from "../../api/queries";
import { EXERCISES } from "../../exercises";
import { DEFAULT_VOICE_SETTINGS } from "../../voice/voiceCoach";
import { Button, ErrorState, Loading } from "../../ui/ui";
import { clamp, DEFAULT_REST_S, estimateMinutes, LIMITS, loadPlan, needs, savePlan, SELF_DEFAULT, todayItems, type PlanItem } from "./plan";

const VIEW_TEXT = { side: "옆모습 촬영", front: "앞모습 촬영" } as const;

function PlanTable({ items }: { items: readonly PlanItem[] }) {
  return (
    <table className="table plan-table">
      <caption className="sr-only">오늘 할 운동</caption>
      <thead>
        <tr>
          <th scope="col">운동</th>
          <th scope="col">세트 × 횟수</th>
          <th scope="col">촬영</th>
        </tr>
      </thead>
      <tbody>
        {items.map((i) => {
          const d = EXERCISES.get(i.exerciseId);
          return (
            <tr key={i.exerciseId}>
              <th scope="row">{d?.name ?? i.exerciseId}</th>
              <td className="num">
                {i.sets}세트 × {i.reps}회
              </td>
              <td>{d ? VIEW_TEXT[d.view] : ""}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** 코치가 운동 구성과 함께 남긴 메모 */
function CoachNote({ note }: { note: string | null | undefined }) {
  if (!note) return null;
  return (
    <section className="coach-note" aria-labelledby="coach-note-title">
      <h2 id="coach-note-title">코치 메모</h2>
      <p>{note}</p>
    </section>
  );
}

function SelfPicker({ value, onChange }: { value: PlanItem[]; onChange: (v: PlanItem[]) => void }) {
  const get = (id: string) => value.find((i) => i.exerciseId === id);
  const toggle = (id: string, on: boolean) =>
    onChange(on ? [...value, { exerciseId: id, ...SELF_DEFAULT }] : value.filter((i) => i.exerciseId !== id));
  const update = (id: string, patch: Partial<PlanItem>) => onChange(value.map((i) => (i.exerciseId === id ? { ...i, ...patch } : i)));

  return (
    <fieldset className="picker">
      <legend>하고 싶은 운동을 골라요</legend>
      <ul>
        {[...EXERCISES.values()].map((d) => {
          const item = get(d.id);
          return (
            <li key={d.id}>
              <label className="check">
                <input type="checkbox" checked={!!item} onChange={(e) => toggle(d.id, e.target.checked)} />
                {d.name} <span className="muted">· {VIEW_TEXT[d.view]}{d.aid ? ` · ${d.aid}` : ""}</span>
              </label>
              {item && (
                <span className="picker-numbers">
                  <label>
                    세트
                    <input type="number" inputMode="numeric" min={LIMITS.sets[0]} max={LIMITS.sets[1]} value={item.sets} onChange={(e) => update(d.id, { sets: clamp(Number(e.target.value), LIMITS.sets) })} />
                  </label>
                  <label>
                    횟수
                    <input type="number" inputMode="numeric" min={LIMITS.reps[0]} max={LIMITS.reps[1]} value={item.reps} onChange={(e) => update(d.id, { reps: clamp(Number(e.target.value), LIMITS.reps) })} />
                  </label>
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}

export function TodayPage() {
  const program = useProgram();
  const navigate = useNavigate();
  const [picked, setPicked] = useState<PlanItem[]>([]);

  if (program.isPending) return <Loading />;
  if (program.isError) return <ErrorState error={program.error} onRetry={() => void program.refetch()} />;

  const assigned = todayItems(program.data, new Date()).filter((i) => EXERCISES.has(i.exerciseId));
  const items = assigned.length ? assigned : picked;

  const start = () => {
    const prev = loadPlan();
    savePlan({
      items,
      source: assigned.length ? "program" : "self",
      restS: prev?.restS ?? DEFAULT_REST_S,
      voice: prev?.voice ?? DEFAULT_VOICE_SETTINGS,
      skeleton: prev?.skeleton ?? false,
    });
    navigate("/workout/check");
  };

  return (
    <>
      {assigned.length > 0 ? (
        <>
          <h1>오늘은 {assigned.length}가지 운동을 해요</h1>
          <p>
            약 {estimateMinutes(assigned)}분{needs(assigned)}
          </p>
          <PlanTable items={assigned} />
          <CoachNote note={program.data?.note} />
        </>
      ) : (
        <>
          <h1>오늘의 운동</h1>
          <CoachNote note={program.data?.note} />
          <p>{program.data ? "오늘은 정해진 운동이 없어요. 하고 싶은 운동을 골라도 돼요." : "아직 코치가 정한 운동이 없어요. 하고 싶은 운동을 골라요."}</p>
          <SelfPicker value={picked} onChange={setPicked} />
          {picked.length > 0 && (
            <p>
              약 {estimateMinutes(picked)}분{needs(picked)}
            </p>
          )}
        </>
      )}
      <Button variant="primary" onClick={start} disabled={items.length === 0}>
        운동 시작
      </Button>
    </>
  );
}
