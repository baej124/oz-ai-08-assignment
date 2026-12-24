/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";

// 운동 정의 YAML은 저장소 루트의 exercises/에 있다(서버와 함께 쓴다).
const exercisesDir = fileURLToPath(new URL("../../exercises", import.meta.url));

/**
 * 개발 서버 전용. MediaPipe는 Worker 안에서 public/mediapipe/wasm의 모듈을 import()로 불러오는데,
 * 개발 서버가 그 주소에 "?import"를 붙이면 public 파일을 내주지 않는다(404). 이 경로에서만 떼어 낸다.
 * 배포 빌드는 주소를 바꾸지 않으므로 상관없다.
 */
function mediapipePublicImport(): Plugin {
  return {
    name: "mediapipe-public-import",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        if (req.url?.startsWith("/mediapipe/")) req.url = req.url.replace(/[?&]import\b/, "");
        next();
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), mediapipePublicImport()],
  resolve: { alias: { "@exercises": exercisesDir } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    fs: { allow: [".", exercisesDir] },
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      include: ["src/engine/**/*.ts"],
      exclude: ["src/**/*.test.ts", "src/engine/testing/**"],
      reporter: ["text", "json-summary"],
      // PLAN P1 완료 조건: 측정 엔진 분기 커버리지 90% 이상
      thresholds: { branches: 90 },
    },
  },
});
