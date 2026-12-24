// 관리자 화면의 문장(DESIGN 7.7): 역할·상태·감사 기록 이름.
import type { AuditEventOut, Role, UserOut } from "../../api/client";

export const ROLE_TEXT: Record<Role, string> = { admin: "관리자", coach: "코치", member: "회원" };
/** "~(으)로" 조사를 붙인 역할 이름 */
export const ROLE_TO: Record<Role, string> = { admin: "관리자로", coach: "코치로", member: "회원으로" };
export const STATUS_TEXT: Record<UserOut["status"], string> = { active: "사용 중", disabled: "비활성", deletion_requested: "삭제 요청" };

const ACTION_TEXT: Record<string, string> = {
  "user.invite": "초대",
  "user.join": "초대 수락",
  "user.update": "계정 변경",
  "assignment.create": "코치 배정",
  "assignment.end": "코치 배정 종료",
  "settings.update": "기관 설정 변경",
  "member.view": "회원 기록 열람",
  "member.view_denied": "회원 기록 열람 거부",
  "program.view": "운동 구성 열람",
  "program.view_denied": "운동 구성 열람 거부",
  "program.update": "운동 구성 변경",
  "program.update_denied": "운동 구성 변경 거부",
  "consent.grant": "동의",
  "consent.revoke": "동의 철회",
  "data.export": "내 데이터 내려받기",
  "data.delete_request": "데이터 삭제 요청",
};

export function actionText(action: string): string {
  return ACTION_TEXT[action] ?? action;
}

type Change = { from?: unknown; to?: unknown };
const isChange = (v: unknown): v is Change => typeof v === "object" && v !== null && "to" in v;
const roleOrRaw = (v: unknown) => (typeof v === "string" && v in ROLE_TEXT ? ROLE_TEXT[v as Role] : String(v));
const statusOrRaw = (v: unknown) => (typeof v === "string" && v in STATUS_TEXT ? STATUS_TEXT[v as UserOut["status"]] : String(v));
const onOff = (v: unknown) => (v ? "켬" : "끔");

/** 감사 기록의 자세한 내용(바뀐 값). 모르는 기록은 빈 문자열 */
export function auditDetail(e: Pick<AuditEventOut, "action" | "meta">): string {
  const m = e.meta ?? {};
  const parts: string[] = [];
  if (isChange(m.role)) parts.push(`역할 ${roleOrRaw(m.role.from)} → ${roleOrRaw(m.role.to)}`);
  if (isChange(m.status)) parts.push(`상태 ${statusOrRaw(m.status.from)} → ${statusOrRaw(m.status.to)}`);
  if (isChange(m.external_llm_enabled)) parts.push(`외부 LLM 사용 ${onOff(m.external_llm_enabled.from)} → ${onOff(m.external_llm_enabled.to)}`);
  if (isChange(m.retention_days)) parts.push(`보관 기간 ${String(m.retention_days.from)}일 → ${String(m.retention_days.to)}일`);
  if (e.action === "user.invite" && typeof m.role === "string") parts.push(`역할 ${roleOrRaw(m.role)}`);
  if (e.action === "program.update" && typeof m.version === "number") parts.push(`${m.version}판`);
  return parts.join(", ");
}

export const RETENTION = { min: 30, max: 3650 } as const;

/** 보관 기간 입력 확인. 맞으면 null */
export function retentionProblem(raw: string): string | null {
  const n = Number(raw);
  if (!Number.isInteger(n) || n < RETENTION.min || n > RETENTION.max) return `보관 기간은 ${RETENTION.min}일에서 ${RETENTION.max}일 사이의 정수로 입력해 주세요.`;
  return null;
}
