// 동의와 사용 안내(DESIGN 6장 /welcome, SPEC 5.1 U1). 필수 동의와 건강 관련 정보 동의를 따로 받는다.
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, errorMessage, type ConsentType, type Me } from "../../api/client";
import { qk, useDocumentVersions } from "../../api/queries";
import { Button, ErrorState, Loading, MedicalNotice } from "../../ui/ui";
import { CONSENT_ORDER, CONSENT_TEXT, hasConsent } from "./consents";

export function WelcomePage({ me }: { me: Me }) {
  const versions = useDocumentVersions();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [checked, setChecked] = useState<Partial<Record<ConsentType, boolean>>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (versions.isPending) return <Loading />;
  if (versions.isError) return <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />;
  const v = versions.data;
  const isOn = (t: ConsentType) => checked[t] ?? hasConsent(me, t, v);
  const ready = v.required.every((t) => isOn(t));

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      for (const t of CONSENT_ORDER) {
        if (isOn(t) && !hasConsent(me, t, v)) {
          await api(`/me/consents/${t}`, { method: "POST", body: { document_version: v.versions[t] } });
        }
      }
      await qc.invalidateQueries({ queryKey: qk.me });
      navigate("/", { replace: true });
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  };

  return (
    <>
      <h1>시작하기 전에</h1>
      <section aria-labelledby="howto">
        <h2 id="howto">이렇게 써요</h2>
        <ol className="steps">
          <li>카메라에서 2~3 m 떨어져 머리부터 발끝까지 보이게 서요.</li>
          <li>운동마다 옆모습이나 앞모습으로 서라고 안내해요.</li>
          <li>화면을 보지 않아도 소리로 횟수와 안내를 들을 수 있어요.</li>
          <li>아프면 언제든 중지를 누르거나 Esc·스페이스 키를 눌러요.</li>
        </ol>
      </section>

      <section aria-labelledby="consents">
        <h2 id="consents">동의</h2>
        <p className="muted">문서 판 {v.versions.service} (초안). 선택 동의를 하지 않아도 운동 기능은 모두 쓸 수 있어요.</p>
        {CONSENT_ORDER.map((t) => {
          const c = CONSENT_TEXT[t];
          const id = `consent-${t}`;
          return (
            <fieldset key={t} className="consent">
              <legend>
                {c.title} <span className={c.required ? "tag tag-required" : "tag"}>{c.required ? "필수" : "선택"}</span>
              </legend>
              <ul>
                {c.points.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
              <label className="check" htmlFor={id}>
                <input id={id} type="checkbox" checked={isOn(t)} onChange={(e) => setChecked({ ...checked, [t]: e.target.checked })} />
                {c.title}에 동의해요
              </label>
            </fieldset>
          );
        })}
      </section>

      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      <Button variant="primary" onClick={submit} busy={busy} busyLabel="저장 중" disabled={!ready}>
        동의하고 시작하기
      </Button>
      {!ready && <p className="field-help">필수 동의 두 가지에 모두 동의해야 운동을 시작할 수 있어요.</p>}
      <MedicalNotice />
    </>
  );
}
