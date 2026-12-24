// 자리 표시 화면. 실제 화면은 P4에서 DESIGN.md에 따라 만든다.
import { lazy, Suspense } from "react";
import { ENGINE_VERSION } from "./engine/version";

export const MEDICAL_NOTICE =
  "이 서비스는 의료기기가 아니며 질병을 판단할 수 없습니다. 통증이나 질환이 있으면 의사와 상담하세요.";

// 개발용 측정 화면. 배포 빌드에서는 import.meta.env.DEV가 false로 바뀌어 코드째 빠진다.
const DevMeasure = import.meta.env.DEV ? lazy(() => import("./features/dev/DevMeasure")) : null;

export function App() {
  if (DevMeasure && window.location.pathname === "/dev/measure") {
    return (
      <Suspense fallback={null}>
        <DevMeasure />
      </Suspense>
    );
  }
  return (
    <main className="page">
      <h1>하체 운동 코치</h1>
      <p>개발 중인 화면입니다. 엔진 {ENGINE_VERSION}</p>
      <p className="notice">{MEDICAL_NOTICE}</p>
    </main>
  );
}
