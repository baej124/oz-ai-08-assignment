// 로그인과 초대 수락(DESIGN 6장 /login, /invite/:token). 모든 역할이 쓰므로 "~해요"로 쓴다.
import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, errorMessage, type Me } from "../../api/client";
import { qk } from "../../api/queries";
import { homeFor } from "./home";
import { Button, MedicalNotice } from "../../ui/ui";

interface LoginOut {
  me: Me;
  csrf_token: string;
}

export function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await api<LoginOut>("/auth/login", { method: "POST", body: { email, password } });
      qc.clear();
      qc.setQueryData(qk.me, out.me);
      navigate(homeFor(out.me, params.get("next")), { replace: true });
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <main className="page page-narrow">
      <h1>하체 운동 코치</h1>
      <p>기관에서 받은 계정으로 로그인해 주세요.</p>
      <form onSubmit={submit} className="form" noValidate>
        <label className="field">
          <span>이메일</span>
          <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} aria-invalid={error ? true : undefined} aria-describedby={error ? "login-error" : undefined} />
        </label>
        <label className="field">
          <span>비밀번호</span>
          <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} aria-invalid={error ? true : undefined} aria-describedby={error ? "login-error" : undefined} />
        </label>
        {error && (
          <p id="login-error" className="field-error" role="alert">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" busy={busy} busyLabel="로그인 중" disabled={!email || !password}>
          로그인
        </Button>
      </form>
      <MedicalNotice />
    </main>
  );
}

export function InvitePage() {
  const { token = "" } = useParams();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const tooShort = password.length > 0 && password.length < 10;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, string> = { password };
      if (name.trim()) body.name = name.trim();
      const out = await api<LoginOut>(`/auth/invitations/${encodeURIComponent(token)}/accept`, { method: "POST", body });
      qc.clear();
      qc.setQueryData(qk.me, out.me);
      navigate(homeFor(out.me, null), { replace: true });
    } catch (err) {
      setError(
        err instanceof Error && (err as { status?: number }).status === 404
          ? "초대가 끝났거나 이미 쓰였어요. 기관 담당자에게 새 초대를 요청해 주세요."
          : errorMessage(err),
      );
      setBusy(false);
    }
  };

  return (
    <main className="page page-narrow">
      <h1>초대 수락</h1>
      <p>비밀번호를 정하면 바로 시작할 수 있어요.</p>
      <form onSubmit={submit} className="form" noValidate>
        <label className="field">
          <span>이름 (비워 두면 초대받은 이름을 써요)</span>
          <input autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} maxLength={50} />
        </label>
        <label className="field">
          <span>비밀번호 (10자 이상)</span>
          <input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-invalid={tooShort || undefined} aria-describedby="pw-help" />
        </label>
        <p id="pw-help" className={tooShort ? "field-error" : "field-help"}>
          {tooShort ? "비밀번호를 10자 이상으로 정해 주세요." : "다른 곳에서 쓰지 않는 비밀번호를 써 주세요."}
        </p>
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" busy={busy} busyLabel="확인 중" disabled={password.length < 10}>
          시작하기
        </Button>
      </form>
      <p>
        이미 계정이 있나요? <Link to="/login">로그인</Link>
      </p>
      <MedicalNotice />
    </main>
  );
}
