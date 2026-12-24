import { describe, expect, it } from "vitest";
import { actionText, auditDetail, retentionProblem } from "./admin";

describe("감사 기록 문장", () => {
  it("기록 이름을 한국어로, 모르는 이름은 그대로", () => {
    expect(actionText("program.update")).toBe("운동 구성 변경");
    expect(actionText("member.view_denied")).toBe("회원 기록 열람 거부");
    expect(actionText("something.new")).toBe("something.new");
  });

  it("바뀐 값을 보여 준다", () => {
    expect(auditDetail({ action: "user.update", meta: { role: { from: "coach", to: "admin" }, status: { from: "active", to: "disabled" } } })).toBe(
      "역할 코치 → 관리자, 상태 사용 중 → 비활성",
    );
    expect(auditDetail({ action: "settings.update", meta: { external_llm_enabled: { from: false, to: true }, retention_days: { from: 365, to: 400 } } })).toBe(
      "외부 LLM 사용 끔 → 켬, 보관 기간 365일 → 400일",
    );
    expect(auditDetail({ action: "user.invite", meta: { role: "member" } })).toBe("역할 회원");
    expect(auditDetail({ action: "program.update", meta: { version: 3, items: 2 } })).toBe("3판");
    expect(auditDetail({ action: "member.view", meta: null })).toBe("");
    expect(auditDetail({ action: "user.update", meta: { role: { from: "x", to: "y" } } })).toBe("역할 x → y");
  });
});

describe("보관 기간 입력", () => {
  it("30~3650 사이 정수만 받는다", () => {
    expect(retentionProblem("365")).toBeNull();
    expect(retentionProblem("30")).toBeNull();
    expect(retentionProblem("3650")).toBeNull();
    for (const bad of ["29", "3651", "12.5", "", "abc"]) expect(retentionProblem(bad)).not.toBeNull();
  });
});
