// 코치 화면 자동 시험(PLAN P6 완료 조건): 코치가 바꾼 운동 구성이 회원의 오늘 화면에 나오고, 그 과정이 감사 기록에 남는다.
// 마지막에 오늘이 아닌 요일로 한 판 더 저장해, 회원 화면 시험(직접 고르기)이 다시 돌아가게 둔다.
import { expect, test, type Page } from "@playwright/test";
import { ACCOUNTS, checkServer, kstWeekday, login, logout } from "./staff";

const WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"];

test.beforeAll(async ({ request }) => checkServer(request));

/** 회원 상세 → 운동 구성 편집 화면 */
async function openProgram(page: Page) {
  await expect(page).toHaveURL(/\/coach$/);
  await page.getByRole("table", { name: "담당 회원" }).getByRole("link", { name: ACCOUNTS.member1.name }).click();
  await expect(page.getByRole("heading", { level: 1, name: ACCOUNTS.member1.name })).toBeVisible();
  await page.getByRole("link", { name: "운동 구성 바꾸기" }).click();
  await expect(page.getByRole("heading", { level: 1, name: `${ACCOUNTS.member1.name}의 운동 구성` })).toBeVisible();
}

/** 스쿼트 하나만, 정해진 요일 하나만 남긴다 */
async function squatOnly(page: Page, sets: number, reps: number, weekday: number) {
  for (const label of await page.locator(".program-editor > li > label.check").all()) {
    const box = label.locator("input[type=checkbox]");
    const isSquat = (await label.textContent())?.startsWith("스쿼트") ?? false;
    if (isSquat) await box.check();
    else if (await box.isChecked()) await box.uncheck();
  }
  const item = page.getByRole("group", { name: "스쿼트 설정" });
  await item.getByLabel("세트").fill(String(sets));
  await item.getByLabel("횟수").fill(String(reps));
  for (const [i, w] of WEEKDAYS.entries()) {
    const day = item.getByRole("checkbox", { name: w, exact: true });
    if (i === weekday) await day.check();
    else await day.uncheck();
  }
}

test("coach: 운동 구성과 메모를 바꾸면 회원 오늘 화면에 나오고 감사 기록에 남음", async ({ page }) => {
  const today = kstWeekday();
  const memo = `무릎이 발끝 방향을 향하게 천천히 내려가 주세요. (${Date.now()})`;

  await login(page, ACCOUNTS.coach.email);
  await expect(page.getByRole("heading", { level: 1, name: /^담당 회원 \d+명$/ })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("coach-members-1280.png"), fullPage: true });
  await openProgram(page);
  await squatOnly(page, 1, 10, today);

  // 쓸 수 없는 표현이 있으면 저장하지 않고 그 표현을 알려 준다.
  const note = page.getByLabel(/회원에게 보이는 메모/);
  await note.fill("재활 운동으로 정상 범위까지 해 주세요");
  await page.getByRole("button", { name: "저장" }).click();
  await expect(page.getByText("쓸 수 없는 표현: 재활, 정상. 다른 표현으로 바꿔 주세요.")).toBeVisible();

  await note.fill(memo);
  await page.getByRole("button", { name: "저장" }).click();
  await expect(page.getByText(/^\d+판으로 저장했습니다/)).toBeVisible();
  const version = Number((await page.getByText(/^\d+판으로 저장했습니다/).textContent())?.match(/^\d+/)?.[0]);
  const history = page.getByRole("region", { name: "변경 이력" });
  await expect(history.getByText(`${version}판`, { exact: true })).toBeVisible();
  await expect(history.getByText(`메모: ${memo}`)).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("coach-program-1280.png"), fullPage: true });

  // 회원 상세에도 새 판이 보인다.
  await page.getByRole("link", { name: "회원 상세로" }).click();
  await expect(page.getByText(`코치 메모: ${memo}`)).toBeVisible();
  await expect(page.getByText("시험 중인 기능: 자세 분류 모델 결과")).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("coach-detail-1280.png"), fullPage: true });

  // 담당이 아니거나 없는 회원은 존재를 알려 주지 않는다.
  await page.goto("/coach/members/00000000-0000-4000-8000-000000000000");
  await expect(page.getByText("이 기록을 찾을 수 없습니다. 담당 회원인지 확인해 주세요.")).toBeVisible();
  await logout(page);

  // 회원의 오늘 화면
  await login(page, ACCOUNTS.member1.email);
  await expect(page.getByRole("heading", { level: 1, name: "오늘은 1가지 운동을 해요" })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: "스쿼트" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "1세트 × 10회" })).toBeVisible();
  const coachNote = page.getByRole("region", { name: "코치 메모" });
  await expect(coachNote.getByText(memo)).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("member-today-program-1280.png"), fullPage: true });
  await logout(page);

  // 감사 기록: 누가 누구의 운동 구성을 바꿨는지
  await login(page, ACCOUNTS.admin.email);
  await page.getByRole("navigation", { name: "관리자 메뉴" }).getByRole("link", { name: "감사 기록" }).click();
  const update = page
    .getByRole("table", { name: "감사 기록" })
    .getByRole("row")
    .filter({ hasText: "운동 구성 변경" })
    .filter({ hasText: `${version}판` })
    .first();
  await expect(update).toContainText(ACCOUNTS.coach.name);
  await expect(update).toContainText(ACCOUNTS.member1.name);
  await expect(page.getByRole("row").filter({ hasText: "회원 기록 열람" }).filter({ hasText: ACCOUNTS.member1.name }).first()).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("admin-audit-1280.png"), fullPage: true });
  await logout(page);

  // 정리: 오늘이 아닌 요일로 바꿔, 회원 화면 시험이 직접 고르기로 시작하게 둔다.
  await login(page, ACCOUNTS.coach.email);
  await openProgram(page);
  await squatOnly(page, 2, 10, (today + 1) % 7);
  await page.getByLabel(/회원에게 보이는 메모/).fill("");
  await page.getByRole("button", { name: "저장" }).click();
  await expect(page.getByText(`${version + 1}판으로 저장했습니다`, { exact: false })).toBeVisible();
});
