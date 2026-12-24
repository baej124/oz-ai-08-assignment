// 기관 설정(SPEC A4)과 운동 정의 목록. 전문가 검토 전인 운동은 표시한다(SPEC 4).
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, type SettingsOut } from "../../api/client";
import { qk, useExercises, useSettings } from "../../api/queries";
import { Button, ErrorState, Loading } from "../../ui/ui";
import { STAFF_LOADING } from "../staff/text";
import { RETENTION, retentionProblem } from "./admin";

const VIEW_TEXT = { side: "옆모습", front: "앞모습" } as const;

function SettingsForm({ current }: { current: SettingsOut }) {
  const qc = useQueryClient();
  const [llm, setLlm] = useState(current.external_llm_enabled);
  const [days, setDays] = useState(String(current.retention_days));
  const [shown, setShown] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const save = useMutation({
    mutationFn: () => api<SettingsOut>("/admin/settings", { method: "PATCH", body: { external_llm_enabled: llm, retention_days: Number(days) } }),
    onSuccess: async (out) => {
      qc.setQueryData(qk.settings, out);
      setSaved(true);
      await qc.invalidateQueries({ queryKey: qk.audit });
    },
  });

  return (
    <form
      className="form"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        const p = retentionProblem(days);
        setShown(p);
        setSaved(false);
        if (!p) save.mutate();
      }}
    >
      <label className="check">
        <input type="checkbox" checked={llm} onChange={(e) => setLlm(e.target.checked)} />
        외부 LLM 사용
      </label>
      <p className="field-help">켜도 외부 LLM 전송에 동의한 회원의 기록만 쓸 수 있습니다. 영상과 관절 좌표는 어떤 경우에도 보내지 않습니다.</p>
      <div className="field">
        <label htmlFor="retention">기록 보관 기간(일)</label>
        <input
          id="retention"
          type="number"
          inputMode="numeric"
          min={RETENTION.min}
          max={RETENTION.max}
          value={days}
          aria-invalid={shown ? true : undefined}
          aria-describedby="retention-help"
          onChange={(e) => setDays(e.target.value)}
        />
        <p id="retention-help" className="field-help">
          {RETENTION.min}~{RETENTION.max}일. 기간이 지난 기록을 자동으로 지우는 작업은 아직 제공하지 않습니다.
        </p>
        {shown && (
          <p className="field-error" role="alert">
            {shown}
          </p>
        )}
      </div>
      {save.isError && (
        <p className="field-error" role="alert">
          {errorMessage(save.error, "staff")}
        </p>
      )}
      {saved && (
        <p className="banner" role="status">
          설정을 저장했습니다.
        </p>
      )}
      <div className="actions">
        <Button type="submit" variant="primary" busy={save.isPending} busyLabel="저장 중">
          설정 저장
        </Button>
      </div>
    </form>
  );
}

function Exercises() {
  const list = useExercises();
  if (list.isPending) return <Loading label={STAFF_LOADING} />;
  if (list.isError) return <ErrorState tone="staff" error={list.error} onRetry={() => void list.refetch()} />;
  return (
    <table className="data-table">
      <caption>운동 정의</caption>
      <thead>
        <tr>
          <th scope="col">운동</th>
          <th scope="col">판</th>
          <th scope="col">촬영</th>
          <th scope="col">검토</th>
        </tr>
      </thead>
      <tbody>
        {list.data.map((x) => (
          <tr key={x.id}>
            <td data-label="운동">{x.name}</td>
            <td data-label="판" className="num">
              {x.version}
            </td>
            <td data-label="촬영">{VIEW_TEXT[x.view]}</td>
            <td data-label="검토">{x.reviewed ? "전문가 검토 완료" : <span className="tag">전문가 검토 전</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function SettingsPage() {
  const settings = useSettings();
  if (settings.isPending) return <Loading label={STAFF_LOADING} />;
  if (settings.isError) return <ErrorState tone="staff" error={settings.error} onRetry={() => void settings.refetch()} />;
  return (
    <>
      <h1>기관 설정</h1>
      <p className="muted">{settings.data.name}</p>
      <SettingsForm current={settings.data} />
      <section aria-labelledby="exercises-title">
        <h2 id="exercises-title">운동 정의</h2>
        <p className="field-help">전문가 검토 전인 운동도 쓸 수 있지만, 기준값은 검토 후 바뀔 수 있습니다.</p>
        <Exercises />
      </section>
    </>
  );
}
