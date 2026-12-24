import type { Me } from "../../api/client";

/** 로그인한 뒤 갈 곳: 역할별 첫 화면. 회원이 가려던 주소가 있으면 그곳 */
export function homeFor(me: Me, next: string | null): string {
  if (me.role === "coach") return "/coach";
  if (me.role === "admin") return "/admin/users";
  // 다른 사이트로 보내는 주소는 받지 않는다.
  if (next && next.startsWith("/") && !next.startsWith("//")) return next;
  return "/";
}
