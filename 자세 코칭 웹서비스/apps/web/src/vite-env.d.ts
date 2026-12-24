/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** "1"이면 시험용 빌드: 관절 좌표 기록 재생을 넣는다(PLAN P4). 배포 빌드에서는 비워 둔다 */
  readonly VITE_POSE_REPLAY?: string;
  /** "1"이면 관절 좌표 기록 고정 데이터를 다시 만든다(vitest 전용) */
  readonly VITE_UPDATE_POSE_FIXTURE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
