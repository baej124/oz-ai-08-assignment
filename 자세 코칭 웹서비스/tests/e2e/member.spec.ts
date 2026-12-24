// 회원 화면 자동 시험(PLAN P4). 카메라 대신 관절 좌표 기록 파일(측정 엔진 합성기로 만든 옆모습 스쿼트 10회)을 재생한다.
// 시험 전용 빌드(VITE_POSE_REPLAY=1)에서만 재생 기능이 들어간다. 서버는 127.0.0.1:8000에 떠 있어야 한다.
import { expect, test, type Page } from "@playwright/test";
import { createRequire } from "node:module";
import { join } from "node:path";

const fromWeb = createRequire(join(__dirname, "..", "..", "apps", "web", "package.json"));
const { default: AxeBuilder } = fromWeb("@axe-core/playwright") as typeof import("@axe-core/playwright");

const FIXTURE = join(__dirname, "..", "fixtures", "pose", "squat-side-10.json");
const FIXTURE_URL = "/__e2e__/squat-side-10.json";
const SPEED = 4; // 기록 시간을 4배 빠르게 재생(프레임 시각은 기록 그대로)
const MEMBER = "member1.a@demo.invalid";
// 시연 데이터에서 동의하지 않은 회원(동의 화면 시험용)
const NEW_MEMBER = "member2.a@demo.invalid";

test.beforeAll(async ({ request }) => {
  const res = await request.get("/api/v1/health/ready").catch(() => null);
  expect(res?.ok(), "서버(127.0.0.1:8000)가 떠 있지 않아요. docker compose -f compose.yaml -f compose.dev.yaml up -d --build").toBe(true);
  expect(process.env.LBC_DEMO_PASSWORD, ".env에 LBC_DEMO_PASSWORD가 필요해요").toBeTruthy();
});

async function prepareReplay(page: Page) {
  await page.route(`**${FIXTURE_URL}`, (route) => route.fulfill({ path: FIXTURE, contentType: "application/json" }));
  await page.addInitScript(
    ([url, speed]) => {
      sessionStorage.setItem("lbc.replay.url", url);
      sessionStorage.setItem("lbc.replay.speed", speed);
    },
    [FIXTURE_URL, String(SPEED)] as const,
  );
}

async function login(page: Page, email = MEMBER) {
  await page.goto("/login");
  await page.getByLabel("이메일").fill(email);
  await page.getByLabel("비밀번호").fill(process.env.LBC_DEMO_PASSWORD ?? "");
  await page.getByRole("button", { name: "로그인" }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

/** 오늘 화면에서 스쿼트 1세트 10회를 고르고 운동 전 확인을 지나 운동 화면까지 */
async function startSquat(page: Page) {
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // 배정된 운동이 없으면 직접 고른다(시연 데이터에는 운동 구성이 없다).
  const pick = page.getByRole("checkbox", { name: /^스쿼트/ });
  await pick.check();
  const row = page.locator("li", { has: pick });
  await row.getByLabel("세트").fill("1");
  await row.getByLabel("횟수").fill("10");
  await page.getByRole("button", { name: "운동 시작" }).click();

  await expect(page).toHaveURL(/\/workout\/check$/);
  for (const q of ["지금 아픈 곳이 있나요?", "어지럽거나 숨이 많이 차나요?"]) {
    await page.getByRole("group", { name: q }).getByRole("radio", { name: "아니요" }).check();
  }
  await page.getByRole("button", { name: "카메라 켜고 시작" }).click();
  await expect(page).toHaveURL(/\/workout\/camera$/);
}

async function readResult(page: Page) {
  await expect(page.getByRole("heading", { name: "스쿼트 10회를 마쳤어요" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("목표 범위까지 간 반복은 10회예요")).toBeVisible();
  await expect(page.getByRole("button", { name: /번째 반복: 목표 범위까지 감/ })).toHaveCount(10);
  await expect(page.getByText("측정 품질 좋음.")).toBeVisible();
  // 운동 리포트: 외부 전송을 끈 기본 상태에서는 템플릿으로 바로 나온다(SPEC 12장).
  const report = page.getByRole("region", { name: "운동 리포트" });
  await expect(report.getByText("스쿼트 10회를 마쳤어요")).toBeVisible({ timeout: 15_000 });
  await expect(report.getByText("스쿼트: 목표 범위까지 간 반복이 10회예요.")).toBeVisible();
  await expect(report.getByText(/^작성: 정해진 문장/)).toBeVisible();
}

// 반복 하나로 보낼 수 있는 값(SPEC 9.1). 관절 좌표·영상은 없다.
const REP_KEYS = new Set(["seq", "result", "started_at_ms", "duration_ms", "peak", "quality", "cues", "features"]);
const FEATURE_KEYS = new Set(["schema", "shape", "encoding", "data"]);

test("member: 로그인부터 스쿼트 10회 결과 저장까지", async ({ page, baseURL }) => {
  await prepareReplay(page);
  await login(page);
  // 운동하는 동안 나가는 요청을 모두 기록한다(SPEC 14장: 영상과 관절 좌표를 보내지 않음).
  const sent: { url: string; method: string; type: string; body: string | null }[] = [];
  page.on("request", (r) => sent.push({ url: r.url(), method: r.method(), type: r.headers()["content-type"] ?? "", body: r.postData() }));
  await startSquat(page);

  // 기준 측정을 마치면 운동 단계 주소로 바뀐다.
  await expect(page).toHaveURL(/\/workout\/run$/, { timeout: 30_000 });
  await expect(page.getByText("영상은 저장하거나 보내지 않아요")).toBeVisible();
  // 운동 화면 접근성 자동 검사(PLAN P8). 화면이 계속 바뀌므로 한 번만 본다.
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);

  await expect(page).toHaveURL(/\/sessions\/[0-9a-f-]+$/, { timeout: 60_000 });
  await readResult(page);

  // 나간 요청 확인: 같은 출처만, 영상·이미지·파일 업로드 없음, 반복에는 허용한 값만
  const origin = new URL(baseURL ?? "").origin;
  for (const r of sent) {
    expect(new URL(r.url).origin, r.url).toBe(origin);
    expect(r.type, r.url).not.toMatch(/image|video|multipart|octet-stream/);
  }
  const batches = sent.filter((r) => r.method === "POST" && r.url.includes("/reps:batch"));
  expect(batches.length).toBeGreaterThan(0);
  for (const b of batches) {
    const body = JSON.parse(b.body ?? "{}") as { reps: Record<string, unknown>[] };
    expect(Object.keys(body)).toEqual(["reps"]);
    for (const rep of body.reps) {
      for (const k of Object.keys(rep)) expect(REP_KEYS.has(k), `반복 필드 ${k}`).toBe(true);
      if (rep.features) for (const k of Object.keys(rep.features as object)) expect(FEATURE_KEYS.has(k), `특징 필드 ${k}`).toBe(true);
    }
  }
  const largest = Math.max(...sent.map((r) => (r.body ?? "").length));
  expect(largest, "가장 큰 요청 본문(바이트)").toBeLessThan(64_000);

  // 서버에 저장된 것을 다시 읽어도 같다(새로 고침).
  await page.reload();
  await readResult(page);
  await page.screenshot({ path: test.info().outputPath("member-result-1280.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: test.info().outputPath("member-result-390.png"), fullPage: true });

  // 추이에 오늘 기록이 보인다(차트와 같은 내용의 표).
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole("navigation", { name: "회원 메뉴" }).getByRole("link", { name: "추이" }).click();
  await expect(page.getByRole("table", { name: "스쿼트 기록" })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("member-trends-1280.png"), fullPage: true });
});

test("member: 운동 중 연결이 끊겨도 기기에 보관했다가 다시 연결되면 저장", async ({ page, context }) => {
  await prepareReplay(page);
  await login(page);
  await startSquat(page);
  await expect(page).toHaveURL(/\/workout\/run$/, { timeout: 30_000 });

  // 첫 세트가 서버에 열린 뒤(기준 측정 직후) 연결을 끊는다.
  await page.waitForTimeout(500);
  await context.setOffline(true);
  await expect(page.getByText("연결 끊김 · 이 기기에 보관 중")).toBeVisible();

  // 운동은 계속되고, 끝나면 결과 화면에서 보관 중이라고 알린다.
  await expect(page).toHaveURL(/\/sessions\/[0-9a-f-]+$/, { timeout: 60_000 });
  await expect(page.getByText("연결이 끊겨 이 기기에 보관 중이에요. 연결되면 자동으로 저장해요.").first()).toBeVisible();
  const pending = await page.evaluate(() =>
    Object.keys(localStorage)
      .filter((k) => k.startsWith("lbc.outbox.v1."))
      .map((k) => (JSON.parse(localStorage.getItem(k) ?? "{}") as { ops?: unknown[] }).ops?.length ?? 0)
      .reduce((a, b) => a + b, 0),
  );
  expect(pending).toBeGreaterThan(0);

  await context.setOffline(false);
  await readResult(page);
  await expect
    .poll(() => page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("lbc.outbox.v1.")).length))
    .toBe(0);
});

test("member: 필수 동의 → 내 데이터 내려받기 → 동의 철회하면 새 운동을 막음", async ({ page }) => {
  await login(page, NEW_MEMBER);
  // 필수 동의가 없으면 동의 화면으로 보낸다(이전 시험에서 철회했어도 같다).
  await expect(page).toHaveURL(/\/welcome$/);
  await expect(page.getByRole("button", { name: "동의하고 시작하기" })).toBeDisabled();
  await page.getByLabel("서비스 이용 동의에 동의해요").check();
  await page.getByLabel("건강 관련 정보 처리 동의에 동의해요").check();
  await page.getByRole("button", { name: "동의하고 시작하기" }).click();
  await expect(page.getByRole("heading", { name: "오늘의 운동" })).toBeVisible();

  await page.getByRole("navigation", { name: "회원 메뉴" }).getByRole("link", { name: "내 데이터" }).click();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "JSON으로 받기" }).click()]);
  expect(download.suggestedFilename()).toBe("my-exercise-data.json");
  const body = JSON.parse(await (await download.createReadStream()).toArray().then((c) => Buffer.concat(c).toString("utf8"))) as Record<string, unknown>;
  expect(Object.keys(body)).toEqual(expect.arrayContaining(["profile", "consents", "sessions"]));
  await page.screenshot({ path: test.info().outputPath("member-privacy-1280.png"), fullPage: true });

  // 철회는 무엇이 사라지는지 적은 확인 창을 거친다.
  const healthRow = page.locator(".consent-list li", { hasText: "건강 관련 정보 처리 동의" });
  await healthRow.getByRole("button", { name: "동의 철회" }).click();
  const dialog = page.getByRole("dialog", { name: "건강 관련 정보 처리 동의를 철회할까요?" });
  await expect(dialog.getByText("새 운동을 시작할 수 없어요.")).toBeVisible();
  await dialog.getByRole("button", { name: "철회하기" }).click();
  await expect(page.getByText("건강 관련 정보 처리 동의를 철회했어요.")).toBeVisible();
  await expect(healthRow.getByText("동의하지 않음")).toBeVisible();

  await page.getByRole("navigation", { name: "회원 메뉴" }).getByRole("link", { name: "오늘" }).click();
  await expect(page).toHaveURL(/\/welcome$/);
});
