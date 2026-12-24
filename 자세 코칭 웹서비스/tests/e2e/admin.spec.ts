// 관리자 화면 자동 시험(PLAN P6): 초대 → 수락 → 역할 변경 → 담당 배정·종료 → 비활성화, 마지막 관리자 보호, 기관 설정.
// 매번 새 이메일로 초대하므로 다시 돌려도 된다. 바꾼 설정은 원래 값으로 되돌린다.
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { ACCOUNTS, checkServer, login, logout } from "./staff";

test.beforeAll(async ({ request }) => checkServer(request));

const usersTable = (page: Page) => page.getByRole("table", { name: "계정" });
const userRow = (page: Page, name: string) => usersTable(page).getByRole("row").filter({ hasText: name });

async function confirm(page: Page, title: string | RegExp, button: string) {
  const dialog = page.getByRole("dialog", { name: title });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: button }).click();
  await expect(dialog).toBeHidden();
}

test("admin: 초대부터 역할 변경, 담당 배정, 비활성화까지", async ({ page, browser }) => {
  const stamp = Date.now();
  const email = `e2e-${stamp}@demo.invalid`;
  const name = `시험 초대 ${stamp}`;

  await login(page, ACCOUNTS.admin.email);
  await expect(page).toHaveURL(/\/admin\/users$/);
  await expect(page.getByRole("heading", { level: 1, name: "계정과 배정" })).toBeVisible();

  // 초대 주소는 한 번만 보여 준다.
  const invite = page.getByRole("region", { name: "초대" });
  await invite.getByLabel("이메일").fill(email);
  await invite.getByLabel("이름").fill(name);
  await invite.getByLabel("역할").selectOption({ label: "회원" });
  await invite.getByRole("button", { name: "초대 주소 만들기" }).click();
  await expect(invite.getByText(/이 주소는 지금 한 번만 보입니다/)).toBeVisible();
  const link = await invite.getByLabel("초대 주소").inputValue();
  expect(link).toMatch(/\/invite\/[A-Za-z0-9_-]{20,}$/);

  // 초대받은 사람이 다른 브라우저에서 수락한다(비밀번호는 시험마다 새로 만든다).
  const other = await browser.newContext();
  const guest = await other.newPage();
  await guest.goto(new URL(link).pathname);
  await guest.getByLabel(/비밀번호/).fill(`pw-${randomUUID()}`);
  await guest.getByRole("button", { name: "시작하기" }).click();
  await expect(guest).toHaveURL(/\/welcome$/);
  await other.close();

  // 역할 변경: 회원 → 코치
  await page.reload();
  await expect(userRow(page, name)).toContainText("사용 중");
  await userRow(page, name).getByRole("combobox", { name: `${name} 역할` }).selectOption({ label: "코치" });
  await confirm(page, `${name}의 역할을 바꿀까요?`, "역할 바꾸기");
  await expect(userRow(page, name).getByRole("combobox", { name: `${name} 역할` })).toHaveValue("coach");

  // 담당 배정: 새 코치 ↔ 시연 회원 2 A, 그리고 종료
  const assign = page.getByRole("region", { name: "담당 배정" });
  await assign.getByLabel("코치", { exact: true }).selectOption({ label: name });
  await assign.getByLabel(/^회원/).selectOption({ label: ACCOUNTS.member2.name });
  await assign.getByRole("button", { name: "배정", exact: true }).click();
  const assignment = assign.getByRole("table", { name: "진행 중인 배정" }).getByRole("row").filter({ hasText: name });
  await expect(assignment).toContainText(ACCOUNTS.member2.name);
  await page.screenshot({ path: test.info().outputPath("admin-users-1280.png"), fullPage: true });
  await assignment.getByRole("button", { name: `${ACCOUNTS.member2.name} 배정 끝내기` }).click();
  await confirm(page, `${ACCOUNTS.member2.name}의 담당 배정을 끝낼까요?`, "배정 끝내기");
  await expect(assignment).toHaveCount(0);

  // 비활성화는 확인 창을 거친다.
  await userRow(page, name).getByRole("button", { name: `${name} 비활성화` }).click();
  await confirm(page, `${name} 계정을 비활성화할까요?`, "비활성화");
  await expect(userRow(page, name)).toContainText("비활성");

  // 감사 기록에 남는다.
  await page.getByRole("navigation", { name: "관리자 메뉴" }).getByRole("link", { name: "감사 기록" }).click();
  const audit = page.getByRole("table", { name: "감사 기록" });
  await expect(audit.getByRole("row").filter({ hasText: "계정 변경" }).filter({ hasText: name }).filter({ hasText: "상태 사용 중 → 비활성" })).toBeVisible();
  await expect(audit.getByRole("row").filter({ hasText: "계정 변경" }).filter({ hasText: name }).filter({ hasText: "역할 회원 → 코치" })).toBeVisible();
  await expect(audit.getByRole("row").filter({ hasText: "코치 배정 종료" }).filter({ hasText: ACCOUNTS.member2.name }).first()).toBeVisible();
  await expect(audit.getByRole("row").filter({ hasText: "초대 수락" }).filter({ hasText: name })).toBeVisible();
});

test("admin: 마지막 관리자는 역할을 바꿀 수 없음", async ({ page }) => {
  await login(page, ACCOUNTS.admin.email);
  const role = userRow(page, ACCOUNTS.admin.name).getByRole("combobox", { name: `${ACCOUNTS.admin.name} 역할` });
  await role.selectOption({ label: "회원" });
  const dialog = page.getByRole("dialog", { name: `${ACCOUNTS.admin.name}의 역할을 바꿀까요?` });
  await dialog.getByRole("button", { name: "역할 바꾸기" }).click();
  await expect(dialog.getByText("마지막 관리자는 역할을 바꾸거나 비활성화할 수 없습니다. 다른 관리자를 먼저 지정해 주세요.")).toBeVisible();
  await dialog.getByRole("button", { name: "취소" }).click();
  await expect(role).toHaveValue("admin");
  // 다시 불러와도 관리자 그대로
  await page.reload();
  await expect(userRow(page, ACCOUNTS.admin.name).getByRole("combobox", { name: `${ACCOUNTS.admin.name} 역할` })).toHaveValue("admin");
});

test("admin: 기관 설정을 바꾸고 감사 기록 확인 후 되돌림, 검토 전 운동 표시", async ({ page }) => {
  await login(page, ACCOUNTS.admin.email);
  await page.getByRole("navigation", { name: "관리자 메뉴" }).getByRole("link", { name: "기관 설정" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "기관 설정" })).toBeVisible();

  const days = page.getByLabel("기록 보관 기간(일)");
  const before = await days.inputValue();
  const after = String(Number(before) === 3650 ? 3649 : Number(before) + 1);

  // 범위를 벗어나면 보내지 않는다.
  await days.fill("10");
  await page.getByRole("button", { name: "설정 저장" }).click();
  await expect(page.getByText("보관 기간은 30일에서 3650일 사이의 정수로 입력해 주세요.")).toBeVisible();

  await days.fill(after);
  await page.getByRole("button", { name: "설정 저장" }).click();
  await expect(page.getByText("설정을 저장했습니다.")).toBeVisible();

  // 운동 정의: 전문가 검토 전 표시(SPEC 4)
  const exercises = page.getByRole("table", { name: "운동 정의" });
  await expect(exercises.getByRole("row").filter({ hasText: "스쿼트" })).toContainText("전문가 검토 전");
  await page.screenshot({ path: test.info().outputPath("admin-settings-1280.png"), fullPage: true });

  await page.getByRole("navigation", { name: "관리자 메뉴" }).getByRole("link", { name: "감사 기록" }).click();
  await expect(page.getByRole("row").filter({ hasText: "기관 설정 변경" }).filter({ hasText: `보관 기간 ${before}일 → ${after}일` }).first()).toBeVisible();

  // 되돌리기
  await page.getByRole("navigation", { name: "관리자 메뉴" }).getByRole("link", { name: "기관 설정" }).click();
  await page.getByLabel("기록 보관 기간(일)").fill(before);
  await page.getByRole("button", { name: "설정 저장" }).click();
  await expect(page.getByText("설정을 저장했습니다.")).toBeVisible();
  await logout(page);
});
