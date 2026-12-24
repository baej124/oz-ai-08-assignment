// 동의 문구(SPEC 5.1 U1, 11.3). 필수 동의와 건강 관련 정보 동의를 나눠 받는다.
// 문구는 초안이며 R2 전에 법률 검토를 받는다. 판(document_version)은 서버가 정한다.
import type { ConsentType, DocumentVersions, Me } from "../../api/client";

export interface ConsentText {
  title: string;
  required: boolean;
  points: string[];
}

export const CONSENT_TEXT: Record<ConsentType, ConsentText> = {
  service: {
    title: "서비스 이용 동의",
    required: true,
    points: [
      "이름과 이메일로 계정을 만들어요.",
      "운동 기록(반복마다 센 결과, 움직임 범위, 받은 안내)을 서버에 저장해요.",
      "카메라 영상과 사진은 저장하거나 보내지 않아요. 관절 위치도 이 기기에서만 써요.",
      "소속 기관의 담당 코치가 내 운동 기록을 볼 수 있고, 본 기록은 남아요.",
      "보관 기간은 기관이 정해요(기본 1년).",
    ],
  },
  health: {
    title: "건강 관련 정보 처리 동의",
    required: true,
    points: [
      "운동 중 아파서 멈춘 기록 같은 정보는 건강에 관한 정보로 볼 수 있어요.",
      "이런 정보를 다른 정보와 구분해 동의를 받고, 운동 기록과 함께 저장해요.",
      "담당 코치가 이 기록을 보고 운동 구성을 정하는 데 써요.",
    ],
  },
  external_llm: {
    title: "운동 요약을 외부 AI 서비스로 만들기",
    required: false,
    points: [
      "이름, 이메일, 메모 없이 횟수와 움직임 범위 같은 측정값만 보내요.",
      "기관이 허용한 경우에만 써요. 동의하지 않아도 정해진 문장으로 요약을 받아요.",
    ],
  },
  improvement: {
    title: "서비스 개선에 쓰기",
    required: false,
    points: ["이름 없이 측정값을 모아 측정 방식을 고치는 데 써요.", "동의하지 않아도 모든 기능을 그대로 쓸 수 있어요."],
  },
};

export const CONSENT_ORDER: ConsentType[] = ["service", "health", "external_llm", "improvement"];

/** 현재 판으로 동의하지 않은 필수 동의 */
export function missingRequired(me: Me, versions: DocumentVersions): ConsentType[] {
  return versions.required.filter((t) => !me.consents.some((c) => c.type === t && c.document_version === versions.versions[t]));
}

export function hasConsent(me: Me, type: ConsentType, versions: DocumentVersions): boolean {
  return me.consents.some((c) => c.type === type && c.document_version === versions.versions[type]);
}
