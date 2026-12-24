import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "public/mediapipe"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.strict],
    languageOptions: { ecmaVersion: 2023, globals: globals.browser },
    plugins: { "react-hooks": reactHooks, "react-refresh": reactRefresh },
    rules: {
      // 규칙 식은 자체 해석기로만 처리한다(SPEC 4장).
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
    },
  },
  {
    // 측정 엔진은 순수 함수만 둔다. React, 브라우저 API, 다른 화면 코드에 의존하지 않는다(SPEC 6.3).
    files: ["src/engine/**/*.ts"],
    languageOptions: { globals: {} },
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            { group: ["react", "react-dom", "react/*"], message: "engine은 React에 의존하지 않습니다." },
            {
              // 공용 시험 예제(tests/fixtures)는 화면 코드가 아니므로 뺀다.
              group: ["**/features/**", "**/pose/**", "**/voice/**", "**/exercises/**", "**/App", "**/main", "!**/tests/fixtures/**"],
              message: "engine 밖의 화면 코드를 가져오지 않습니다.",
            },
            { group: ["@mediapipe/*"], message: "자세 추정은 pose/에서만 다룹니다." },
          ],
        },
      ],
    },
  },
  {
    // 시험 코드는 결과가 있다는 것을 단언으로 확인한다.
    files: ["src/**/*.test.{ts,tsx}"],
    rules: { "@typescript-eslint/no-non-null-assertion": "off" },
  },
  {
    files: ["*.config.{js,ts}", "scripts/**/*.mjs"],
    languageOptions: { globals: globals.node },
  },
);
