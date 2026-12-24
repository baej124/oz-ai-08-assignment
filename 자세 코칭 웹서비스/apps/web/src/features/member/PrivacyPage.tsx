// 내 데이터(SPEC U11, 11.3): 내려받기(JSON·CSV), 동의 철회, 계정 삭제 요청.
// 삭제와 동의 철회는 무엇이 사라지는지 적은 확인 창을 거친다(DESIGN 12장).
// 동의를 철회하면 새 측정을 막고, 기존 기록을 지울지는 회원이 고른다(SPEC 11.3).
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, apiBlob, errorMessage, type ConsentType, type Me } from "../../api/client";
import { qk, useDocumentVersions } from "../../api/queries";
import { Button, Dialog, ErrorState, Loading, MedicalNotice } from "../../ui/ui";
import { CONSENT_ORDER, CONSENT_TEXT, hasConsent } from "./consents";

type Format = "json" | "csv";

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** 철회하면 사라지는 것 */
function revokeLoss(type: ConsentType): string {
  if (CONSENT_TEXT[type].required) return "새 운동을 시작할 수 없어요. 다시 동의하면 이어서 쓸 수 있어요.";
  if (type === "external_llm") return "운동 요약은 정해진 문장으로만 만들어요.";
  return "앞으로의 측정값을 서비스 개선에 쓰지 않아요.";
}

export function PrivacyPage({ me }: { me: Me }) {
  const versions = useDocumentVersions();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<ConsentType | null>(null);
  const [alsoRecords, setAlsoRecords] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(false);

  if (versions.isPending) return <Loading />;
  if (versions.isError) return <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />;
  const v = versions.data;

  const run = async (key: string, fn: () => Promise<string | null>) => {
    setBusy(key);
    setError(null);
    setMessage(null);
    try {
      const done = await fn();
      if (done) setMessage(done);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  const exportAs = (format: Format) =>
    run(`export-${format}`, async () => {
      const blob = await apiBlob("/me/export", { method: "POST", query: { format } });
      download(blob, `my-exercise-data.${format}`);
      return "내려받았어요.";
    });

  const grant = (t: ConsentType) =>
    run(`grant-${t}`, async () => {
      await api(`/me/consents/${t}`, { method: "POST", body: { document_version: v.versions[t] } });
      await qc.invalidateQueries({ queryKey: qk.me });
      return `${CONSENT_TEXT[t].title}에 동의했어요.`;
    });

  const confirmRevoke = () => {
    const t = revoking;
    if (!t) return;
    setRevoking(null);
    void run(`revoke-${t}`, async () => {
      await api(`/me/consents/${t}`, { method: "DELETE" });
      let extra = "";
      if (alsoRecords) {
        const out = await api<{ deleted_sessions: number }>("/me/deletion-request", { method: "POST", body: { scope: "records" } });
        extra = ` 운동 기록 ${out.deleted_sessions}건을 지웠어요.`;
        await qc.invalidateQueries({ queryKey: ["me", "trends"] });
      }
      await qc.invalidateQueries({ queryKey: qk.me });
      return `${CONSENT_TEXT[t].title}를 철회했어요.${extra}`;
    });
  };

  const deleteAccount = () => {
    setDeletingAccount(false);
    void run("account", async () => {
      await api("/me/deletion-request", { method: "POST", body: { scope: "account" } });
      qc.clear();
      navigate("/login", { replace: true });
      return null;
    });
  };

  return (
    <>
      <h1>내 데이터</h1>
      {message && (
        <p className="banner" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="banner banner-stop" role="alert">
          {error}
        </p>
      )}

      <section aria-labelledby="export-title">
        <h2 id="export-title">내 기록 내려받기</h2>
        <p>계정 정보, 동의 기록, 운동 기록을 파일로 받아요. 영상과 관절 위치는 저장하지 않아서 들어 있지 않아요.</p>
        <p className="actions">
          <Button busy={busy === "export-json"} busyLabel="준비 중" onClick={() => void exportAs("json")} disabled={busy !== null}>
            JSON으로 받기
          </Button>
          <Button busy={busy === "export-csv"} busyLabel="준비 중" onClick={() => void exportAs("csv")} disabled={busy !== null}>
            CSV로 받기
          </Button>
        </p>
      </section>

      <section aria-labelledby="consent-title">
        <h2 id="consent-title">동의</h2>
        <ul className="consent-list">
          {CONSENT_ORDER.map((t) => {
            const on = hasConsent(me, t, v);
            const c = CONSENT_TEXT[t];
            return (
              <li key={t}>
                <div>
                  <strong>{c.title}</strong> <span className="muted">({c.required ? "필수" : "선택"})</span>
                  <p className="muted">{on ? "동의함" : "동의하지 않음"}</p>
                </div>
                {on ? (
                  <Button
                    busy={busy === `revoke-${t}`}
                    busyLabel="철회 중"
                    disabled={busy !== null}
                    onClick={() => {
                      setAlsoRecords(false);
                      setRevoking(t);
                    }}
                  >
                    동의 철회
                  </Button>
                ) : (
                  <Button busy={busy === `grant-${t}`} busyLabel="저장 중" disabled={busy !== null} onClick={() => void grant(t)}>
                    동의하기
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="delete-title">
        <h2 id="delete-title">계정 삭제 요청</h2>
        <p>운동 기록을 모두 지우고 계정을 닫아요. 삭제를 요청하면 바로 로그아웃되고 다시 로그인할 수 없어요.</p>
        <Button variant="danger" busy={busy === "account"} busyLabel="요청 중" disabled={busy !== null} onClick={() => setDeletingAccount(true)}>
          계정 삭제 요청
        </Button>
      </section>

      <MedicalNotice />

      <Dialog open={revoking !== null} title={revoking ? `${CONSENT_TEXT[revoking].title}를 철회할까요?` : ""} onClose={() => setRevoking(null)}>
        {revoking && (
          <>
            <p>{revokeLoss(revoking)}</p>
            <label className="check">
              <input type="checkbox" checked={alsoRecords} onChange={(e) => setAlsoRecords(e.target.checked)} />
              지금까지의 운동 기록도 모두 지우기(되돌릴 수 없어요)
            </label>
            <p className="actions">
              <Button variant="danger" onClick={confirmRevoke}>
                철회하기
              </Button>
              <Button onClick={() => setRevoking(null)}>취소</Button>
            </p>
          </>
        )}
      </Dialog>

      <Dialog open={deletingAccount} title="계정 삭제를 요청할까요?" onClose={() => setDeletingAccount(false)}>
        <ul>
          <li>모든 운동 기록과 결과가 지워져요. 되돌릴 수 없어요.</li>
          <li>바로 로그아웃되고 이 계정으로 다시 로그인할 수 없어요.</li>
          <li>필요하면 먼저 내 기록을 내려받아 두세요.</li>
        </ul>
        <p className="actions">
          <Button variant="danger" onClick={deleteAccount}>
            삭제 요청
          </Button>
          <Button onClick={() => setDeletingAccount(false)}>취소</Button>
        </p>
      </Dialog>
    </>
  );
}
