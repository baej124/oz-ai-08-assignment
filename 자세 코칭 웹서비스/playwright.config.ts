// 화면 자동 시험(PLAN P4~). 실행: npx --prefix apps/web playwright test member (이 폴더에서)
// 시험 파일은 tests/e2e/(SPEC 6.3). 카메라와 MediaPipe 대신 관절 좌표 기록 파일을 재생하는
// 시험 전용 빌드(VITE_POSE_REPLAY=1)를 띄운다.
// 서버는 따로 띄워 둔다: docker compose -f compose.yaml -f compose.dev.yaml up -d --build (127.0.0.1:8000)
import { defineConfig, devices } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

// 시연 계정 비밀번호는 이 폴더 .env의 LBC_DEMO_PASSWORD(환경 변수가 있으면 그것)를 쓴다.
const envFile = join(__dirname, ".env");
if (!process.env.LBC_DEMO_PASSWORD && existsSync(envFile)) {
  const line = readFileSync(envFile, "utf8")
    .split(/\r?\n/)
    .find((l) => l.startsWith("LBC_DEMO_PASSWORD="));
  if (line) process.env.LBC_DEMO_PASSWORD = line.slice("LBC_DEMO_PASSWORD=".length).trim();
}

const PORT = 5173; // 서버의 허용 출처(LBC_ALLOWED_ORIGINS 기본값)에 들어 있는 주소

export default defineConfig({
  testDir: "tests/e2e",
  outputDir: "apps/web/test-results",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: "ko-KR",
    timezoneId: "Asia/Seoul",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 720 } } }],
  webServer: {
    cwd: "apps/web",
    command: `npx vite build --outDir dist-e2e --emptyOutDir && npx vite preview --outDir dist-e2e --port ${PORT} --strictPort`,
    url: `http://127.0.0.1:${PORT}/login`,
    env: { VITE_POSE_REPLAY: "1" },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
