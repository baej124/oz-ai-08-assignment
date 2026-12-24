// 회원 일반 화면의 틀: 위쪽 메뉴(오늘 · 추이 · 내 데이터), 저장 대기 안내.
import { useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { NavLink, useNavigate } from "react-router";
import { api } from "../../api/client";
import { useOnline, useOutboxStatus } from "../../app/hooks";

export const PENDING_TEXT = "연결이 끊겨 이 기기에 보관 중이에요. 연결되면 자동으로 저장해요.";

export function PendingBanner({ userId }: { userId: string }) {
  const s = useOutboxStatus(userId);
  const online = useOnline();
  if (s.pending === 0) return null;
  return (
    <p className="banner banner-adjust" role="status">
      {online ? `저장하지 못한 기록 ${s.pending}건을 보내는 중이에요.` : PENDING_TEXT}
    </p>
  );
}

export function MemberLayout({ userId, children }: { userId: string; children: ReactNode }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  const logout = async () => {
    setBusy(true);
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      // 이미 끝난 로그인이어도 화면은 로그인으로 보낸다.
    }
    qc.clear();
    navigate("/login", { replace: true });
  };

  return (
    <div className="shell">
      <header className="topbar">
        <a className="skip" href="#main">
          본문으로 건너뛰기
        </a>
        <span className="brand">하체 운동 코치</span>
        <nav aria-label="회원 메뉴">
          <NavLink to="/" end>
            오늘
          </NavLink>
          <NavLink to="/trends">추이</NavLink>
          <NavLink to="/privacy">내 데이터</NavLink>
        </nav>
        <button type="button" className="btn btn-link" onClick={logout} disabled={busy}>
          {busy ? "로그아웃 중" : "로그아웃"}
        </button>
      </header>
      <PendingBanner userId={userId} />
      <main id="main" className="page" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
