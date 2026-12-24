// 운동 구성 편집과 변경 이력(PLAN P6). 저장하면 새 판이 생기고 회원의 오늘 화면에 바로 쓰인다.
// 메모의 쓸 수 없는 표현은 서버가 확인하고(422 forbidden_terms), 화면은 그 표현을 알려 준다.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api, ApiError, errorMessage, type ProgramPage as ProgramPageData, type ProgramVersion } from "../../api/client";
import { qk, useCoachProgram } from "../../api/queries";
import { EXERCISES } from "../../exercises";
import { Button, ErrorState, Loading } from "../../ui/ui";
import { clamp, LIMITS } from "../member/plan";
import { STAFF_LOADING } from "../staff/text";
import { dateText, draftFrom, draftProblems, ITEMS_MAX, itemText, NOTE_MAX, WEEKDAYS, type Draft } from "./coach";

const DEFAULT_ITEM = { sets: 2, reps: 10, weekdays: [0, 2, 4] } as const;

function Editor({ memberId, page, onSaved }: { memberId: string; page: ProgramPageData; onSaved: (version: number | null) => void }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => draftFrom(page.current));
  const [note, setNote] = useState(page.current?.note ?? "");
  const [shown, setShown] = useState<string[]>([]);

  const save = useMutation({
    mutationFn: () => api<ProgramVersion>(`/coach/members/${memberId}/program`, { method: "PUT", body: { items: draft, note: note.trim() || null } }),
    onSuccess: async (v) => {
      onSaved(v.version);
      await qc.invalidateQueries({ queryKey: qk.coachProgram(memberId) });
      await qc.invalidateQueries({ queryKey: qk.coachMember(memberId) });
      await qc.invalidateQueries({ queryKey: qk.coachMembers });
    },
  });

  const get = (id: string) => draft.find((i) => i.exercise_id === id);
  const toggle = (id: string, on: boolean) =>
    setDraft(on ? [...draft, { exercise_id: id, ...DEFAULT_ITEM, weekdays: [...DEFAULT_ITEM.weekdays] }] : draft.filter((i) => i.exercise_id !== id));
  const update = (id: string, patch: Partial<Draft[number]>) => setDraft(draft.map((i) => (i.exercise_id === id ? { ...i, ...patch } : i)));
  const toggleDay = (id: string, day: number, on: boolean) => {
    const item = get(id);
    if (!item) return;
    update(id, { weekdays: on ? [...item.weekdays, day].sort((a, b) => a - b) : item.weekdays.filter((d) => d !== day) });
  };

  const problems = draftProblems(draft, note);
  const err = save.error;
  const forbidden = err instanceof ApiError && err.code === "forbidden_terms" && Array.isArray(err.body.terms) ? (err.body.terms as string[]) : [];

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setShown(problems);
    onSaved(null);
    if (problems.length === 0) save.mutate();
  };

  return (
    <form className="form" onSubmit={submit} noValidate>
      <fieldset>
        <legend>운동 (최대 {ITEMS_MAX}개)</legend>
        <ul className="program-editor">
          {[...EXERCISES.values()].map((d) => {
            const item = get(d.id);
            return (
              <li key={d.id}>
                <label className="check">
                  <input type="checkbox" checked={!!item} onChange={(e) => toggle(d.id, e.target.checked)} />
                  {d.name}
                  {d.aid && <span className="muted"> · {d.aid}</span>}
                </label>
                {item && (
                  <div className="program-item" role="group" aria-label={`${d.name} 설정`}>
                    <label className="field">
                      세트
                      <input type="number" inputMode="numeric" min={LIMITS.sets[0]} max={LIMITS.sets[1]} value={item.sets} onChange={(e) => update(d.id, { sets: clamp(Number(e.target.value), LIMITS.sets) })} />
                    </label>
                    <label className="field">
                      횟수
                      <input type="number" inputMode="numeric" min={LIMITS.reps[0]} max={LIMITS.reps[1]} value={item.reps} onChange={(e) => update(d.id, { reps: clamp(Number(e.target.value), LIMITS.reps) })} />
                    </label>
                    <fieldset className="weekdays">
                      <legend>요일</legend>
                      {WEEKDAYS.map((w, idx) => (
                        <label key={w} className="check">
                          <input type="checkbox" checked={item.weekdays.includes(idx)} onChange={(e) => toggleDay(d.id, idx, e.target.checked)} />
                          {w}
                        </label>
                      ))}
                    </fieldset>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </fieldset>

      <div className="field">
        <label htmlFor="program-note">회원에게 보이는 메모 (선택, {NOTE_MAX}자 이하)</label>
        <textarea
          id="program-note"
          rows={3}
          value={note}
          maxLength={NOTE_MAX * 2}
          aria-describedby="program-note-help"
          aria-invalid={forbidden.length > 0 || note.trim().length > NOTE_MAX || undefined}
          onChange={(e) => setNote(e.target.value)}
        />
        <p id="program-note-help" className="field-help">
          {note.trim().length} / {NOTE_MAX}자. 질병 판단이나 의료 행위로 읽힐 수 있는 표현은 저장되지 않습니다.
        </p>
        {forbidden.length > 0 && (
          <p className="field-error" role="alert">
            쓸 수 없는 표현: {forbidden.join(", ")}. 다른 표현으로 바꿔 주세요.
          </p>
        )}
      </div>

      {shown.length > 0 && (
        <ul className="field-error" role="alert">
          {shown.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      {err && forbidden.length === 0 && (
        <p className="field-error" role="alert">
          {errorMessage(err, "staff")}
        </p>
      )}
      <div className="actions">
        <Button type="submit" variant="primary" busy={save.isPending} busyLabel="저장 중">
          저장
        </Button>
        <Link className="btn btn-secondary" to={`/coach/members/${memberId}`}>
          회원 상세로
        </Link>
      </div>
    </form>
  );
}

function History({ history }: { history: ProgramVersion[] }) {
  if (history.length === 0) return <p>변경 이력이 없습니다.</p>;
  return (
    <ol className="history" reversed>
      {history.map((v) => (
        <li key={v.version}>
          <p>
            <strong>{v.version}판</strong> · {dateText(v.created_at)} · {v.created_by_name ?? "알 수 없음"}
          </p>
          <ul>
            {v.items.map((i) => (
              <li key={i.exercise_id}>{itemText(i)}</li>
            ))}
          </ul>
          {v.note && <p className="muted">메모: {v.note}</p>}
        </li>
      ))}
    </ol>
  );
}

export function ProgramPage() {
  const { id = "" } = useParams();
  const page = useCoachProgram(id);
  const [saved, setSaved] = useState<number | null>(null);

  if (page.isPending) return <Loading label={STAFF_LOADING} />;
  if (page.isError)
    return (
      <>
        <ErrorState tone="staff" error={page.error} onRetry={() => void page.refetch()} />
        <p>
          <Link to="/coach">담당 회원 목록으로</Link>
        </p>
      </>
    );

  const p = page.data;
  return (
    <>
      <p>
        <Link to={`/coach/members/${id}`}>← {p.member_name} 상세</Link>
      </p>
      <h1>{p.member_name}의 운동 구성</h1>
      <p className="muted">{p.current ? `지금은 ${p.current.version}판입니다. 저장하면 새 판이 생기고 이전 판은 이력에 남습니다.` : "아직 운동 구성이 없습니다."}</p>
      {/* 새 판을 불러오면 편집 상태를 그 판으로 다시 시작한다 */}
      {saved !== null && (
        <p className="banner" role="status">
          {saved}판으로 저장했습니다. 회원의 오늘 화면에 바로 반영됩니다.
        </p>
      )}
      <Editor key={p.current?.version ?? 0} memberId={id} page={p} onSaved={setSaved} />
      <section aria-labelledby="history-title">
        <h2 id="history-title">변경 이력</h2>
        <History history={p.history} />
      </section>
    </>
  );
}
