// P0 자리 표시 화면. 실제 화면은 P4에서 DESIGN.md에 따라 만든다.
import { ENGINE_VERSION } from "./engine/version";

export const MEDICAL_NOTICE =
  "이 서비스는 의료기기가 아니며 질병을 판단할 수 없습니다. 통증이나 질환이 있으면 의사와 상담하세요.";

export function App() {
  return (
    <main className="page">
      <h1>하체 운동 코치</h1>
      <p>개발 중인 화면입니다. 엔진 {ENGINE_VERSION}</p>
      <p className="notice">{MEDICAL_NOTICE}</p>
    </main>
  );
}
