// 접근성 자동 검사(PLAN P8, SPEC 13장 WCAG 2.2 AA): axe로 주요 화면을 1280·390 px에서 검사하고,
// 키보드만으로 하는 주요 동작(건너뛰기 링크, 로그인, 창 열고 닫기)을 확인한다.
// 화면 낭독기 확인은 사람이 한다(docs/accessibility.md).
import { expect, test, type Page } from "@playwright/test";
import { createRequire } from "node:module";
import { join } from "node:path";
import { ACCOUNTS, checkServer, login } from "./staff";

// 시험 파일은 저장소 루트(tests/e2e)에 있어 apps/web/node_modules를 바로 찾지 못한다.
const fromWeb = createRequire(join(__dirname, "..", "..", "apps", "web", "package.json"));
const { default: AxeBuilder } = fromWeb("@axe-core/playwright") as typeof import("@axe-core/playwright");

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const WIDTHS = [1280, 390];

test.beforeAll(async ({ request }) => checkServer(request));

async function scan(page: Page, name: string) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 720 });
    const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    const found = result.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
    expect(found, `${name} @${width}px`).toEqual([]);
  }
  await page.setViewportSize({ width: 1280, height: 720 });
}

async function visit(page: Page, path: string, ready: RegExp | string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1, name: ready })).toBeVisible();
}

test("a11y: 로그인 화면", async ({ page }) => {
  await visit(page, "/login", "하체 운동 코치");
  await scan(page, "login");
});

test("a11y: 회원 화면", async ({ page }) => {
  await login(page, ACCOUNTS.member1.email);
  await visit(page, "/", /오늘/);
  await scan(page, "today");
  await visit(page, "/trends", "추이");
  await scan(page, "trends");
  await visit(page, "/privacy", /내 데이터/);
  await scan(page, "privacy");

  // 운동 전 확인(오늘 화면에서 고른 뒤)
  await visit(page, "/", /오늘/);
  const pick = page.getByRole("checkbox", { name: /^스쿼트/ });
  if (await pick.isVisible()) await pick.check();
  await page.getByRole("button", { name: "운동 시작" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "운동 전 확인" })).toBeVisible();
  await scan(page, "check");

  // 가장 최근 운동 결과(리포트 포함)
  const trends = (await (await page.request.get("/api/v1/me/trends")).json()) as { points: { session_id: string }[] };
  const last = trends.points.at(-1);
  test.skip(!last, "운동 기록이 없습니다. member 시험을 먼저 돌립니다.");
  await visit(page, `/sessions/${last?.session_id}`, "운동 결과");
  await expect(page.getByRole("region", { name: "운동 리포트" }).getByText(/^작성:/)).toBeVisible({ timeout: 15_000 });
  await scan(page, "result");
});

test("a11y: 코치 화면", async ({ page }) => {
  await login(page, ACCOUNTS.coach.email);
  await visit(page, "/coach", /^담당 회원/);
  await scan(page, "coach members");
  await page.getByRole("table", { name: "담당 회원" }).getByRole("link", { name: ACCOUNTS.member1.name }).click();
  await expect(page.getByRole("heading", { level: 1, name: ACCOUNTS.member1.name })).toBeVisible();
  await page.getByText("시험 중인 기능: 자세 분류 모델 결과").click(); // 접힌 구역도 펼쳐서 검사
  await scan(page, "coach detail");
  await page.getByRole("link", { name: "운동 구성 바꾸기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /의 운동 구성$/ })).toBeVisible();
  await scan(page, "coach program");
});

test("a11y: 관리자 화면", async ({ page }) => {
  await login(page, ACCOUNTS.admin.email);
  await visit(page, "/admin/users", "계정과 배정");
  await scan(page, "admin users");
  await visit(page, "/admin/audit", "감사 기록");
  await scan(page, "admin audit");
  await visit(page, "/admin/settings", "기관 설정");
  await scan(page, "admin settings");
});

test("keyboard: 건너뛰기 링크, 키보드 로그인, 창은 Esc로 닫히고 포커스가 돌아옴", async ({ page }) => {
  // 키보드만으로 로그인
  await page.goto("/login");
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("이메일")).toBeFocused();
  await page.keyboard.type(ACCOUNTS.admin.email);
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("비밀번호")).toBeFocused();
  await page.keyboard.type(process.env.LBC_DEMO_PASSWORD ?? "");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/admin\/users$/);

  // 첫 Tab은 "본문으로 건너뛰기", Enter로 본문에 포커스
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "계정과 배정" })).toBeVisible();
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "본문으로 건너뛰기" });
  await expect(skip).toBeFocused();
  await expect(skip).toBeVisible(); // 포커스를 받으면 보인다
  await page.keyboard.press("Enter");
  await expect(page.locator("main#main")).toBeFocused();

  // 확인 창: 열면 창 안으로, Esc로 닫으면 연 버튼으로 포커스가 돌아온다(DESIGN 12장)
  const row = page.getByRole("table", { name: "계정" }).getByRole("row").filter({ hasText: ACCOUNTS.member2.name });
  const opener = row.getByRole("button", { name: `${ACCOUNTS.member2.name} 비활성화` });
  await opener.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: `${ACCOUNTS.member2.name} 계정을 비활성화할까요?` });
  await expect(dialog).toBeVisible();
  expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(opener).toBeFocused();
  await expect(row).toContainText("사용 중"); // 아무것도 바뀌지 않음
});
