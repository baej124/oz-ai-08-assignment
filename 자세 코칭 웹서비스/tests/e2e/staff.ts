// 코치·관리자 화면 시험의 공통 도우미(PLAN P6). 서버는 127.0.0.1:8000에 떠 있고 시연 데이터가 들어 있어야 한다.
import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const ACCOUNTS = {
  admin: { email: "admin.a@demo.invalid", name: "시연 관리자 A" },
  coach: { email: "coach.a@demo.invalid", name: "시연 코치 A" },
  member1: { email: "member1.a@demo.invalid", name: "시연 회원 1 A" },
  member2: { email: "member2.a@demo.invalid", name: "시연 회원 2 A" },
} as const;

const WEEKDAY = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** 한국 시간 요일(0=월 … 6=일). 서버와 회원 화면이 쓰는 기준과 같다 */
export function kstWeekday(at = new Date()): number {
  return WEEKDAY.indexOf(new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Seoul", weekday: "short" }).format(at));
}

export async function checkServer(request: APIRequestContext) {
  const res = await request.get("/api/v1/health/ready").catch(() => null);
  expect(res?.ok(), "서버(127.0.0.1:8000)가 떠 있지 않습니다. docker compose -f compose.yaml -f compose.dev.yaml up -d --build").toBe(true);
  expect(process.env.LBC_DEMO_PASSWORD, ".env에 LBC_DEMO_PASSWORD가 필요합니다").toBeTruthy();
}

export async function login(page: Page, email: string, password = process.env.LBC_DEMO_PASSWORD ?? "") {
  await page.goto("/login");
  await page.getByLabel("이메일").fill(email);
  await page.getByLabel("비밀번호").fill(password);
  await page.getByRole("button", { name: "로그인" }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

export async function logout(page: Page) {
  await page.getByRole("banner").getByRole("button", { name: "로그아웃" }).click();
  await expect(page).toHaveURL(/\/login$/);
}
