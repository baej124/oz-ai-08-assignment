// 코치·관리자 화면의 틀(DESIGN 6장): 위쪽 메뉴와 로그아웃. 말투는 "~합니다".
import { useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { NavLink, useNavigate } from "react-router";
import { api, type Me } from "../../api/client";

const MENUS = {
  coach: { label: "코치 메뉴", links: [{ to: "/coach", text: "담당 회원", end: false }] },
  admin: {
    label: "관리자 메뉴",
    links: [
      { to: "/admin/users", text: "계정과 배정", end: false },
      { to: "/admin/audit", text: "감사 기록", end: false },
      { to: "/admin/settings", text: "기관 설정", end: false },
    ],
  },
} as const;

export function StaffLayout({ me, children }: { me: Me; children: ReactNode }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const menu = me.role === "admin" ? MENUS.admin : MENUS.coach;

  const logout = async () => {
    setBusy(true);
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {
      // 이미 끝난 로그인이어도 로그인 화면으로 보낸다.
    }
    qc.clear();
    navigate("/login", { replace: true });
  };

  return (
    <div className="shell staff">
      <header className="topbar">
        <a className="skip" href="#main">
          본문으로 건너뛰기
        </a>
        <span className="brand">하체 운동 코치 · {me.org.name}</span>
        <nav aria-label={menu.label}>
          {menu.links.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end}>
              {l.text}
            </NavLink>
          ))}
        </nav>
        <button type="button" className="btn btn-link" onClick={logout} disabled={busy}>
          {busy ? "로그아웃 중" : "로그아웃"}
        </button>
      </header>
      <main id="main" className="page" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
