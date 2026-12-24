/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// 운동 정의 YAML은 저장소 루트의 exercises/에 있다(서버와 함께 쓴다).
const exercisesDir = fileURLToPath(new URL("../../exercises", import.meta.url));

export default defineConfig({
  plugins: [react()],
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
