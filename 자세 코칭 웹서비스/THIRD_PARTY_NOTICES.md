# 제3자 구성 요소 고지

이 저장소가 함께 배포하거나 실행 중에 내려받아 제공하는 구성 요소다. 패키지 의존성 전체 목록은 `uv.lock`, `apps/web/package-lock.json`에 있다.

## MediaPipe 자세 추정 모델 (Pose Landmarker)

모델 파일은 저장소에 커밋하지 않는다. `apps/web/scripts/fetch-mediapipe.mjs`가 빌드할 때 받아 아래 SHA-256과 맞는지 확인하고, 다르면 빌드를 멈춘다. 브라우저에는 이 서비스가 직접 제공하며 CDN을 쓰지 않는다(SPEC 6.2).

| 파일 | 크기(바이트) | SHA-256 | 출처 |
|---|---|---|---|
| `pose_landmarker_lite.task` (float16) | 5,777,746 | `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a` | `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task` |
| `pose_landmarker_full.task` (float16) | 9,398,198 | `4eaa5eb7a98365221087693fcc286334cf0858e2eb6e15b506aa4a7ecdcec4ad` | `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task` |

- **라이선스: Apache License 2.0.** 모델 카드 「Model Card BlazePose GHUM 3D」(Google, 2021-04-16) 본문에 "LICENSED UNDER Apache License, Version 2.0"이라고 적혀 있다.
  - 확인한 모델 카드 PDF: `https://huggingface.co/litert-community/MediaPipe-PoseLandmarker-Full` 저장소의 `Model Card BlazePose GHUM 3D.pdf`, SHA-256 `e982460cedece5ad9a46aa8f13523328e9ab95d7d5b2b8c99b33f13f6a79ca86` (2026-12-24 확인)
  - 공식 안내 페이지(`https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker`)는 이 저장소들을 모델 카드로 연결한다. 받은 파일 크기는 모델 카드에 적힌 크기와 같다.
- 모델 카드의 사용 범위: 한 사람의 전신 자세 추정. 감시와 신원 식별은 범위 밖이라고 적혀 있으며, 이 서비스도 그런 용도로 쓰지 않는다.
- 공식 문서는 Heavy 모델도 제공한다. 지금은 Full(기본)과 Lite(저사양 기기용)만 받는다. 실제 프레임 속도는 P2에서 잰다.
- "latest" 주소는 바뀔 수 있다. 내용이 바뀌면 해시 확인에서 빌드가 멈추므로, 새 파일을 검토한 뒤에 해시를 갱신한다.

## @mediapipe/tasks-vision 1.5.0

- 라이선스: Apache License 2.0 (패키지 `package.json`의 `license` 값)
- WASM 파일을 이 패키지에서 복사해 `public/mediapipe/wasm`으로 제공한다.

## Wanted Sans 1.0.3 (글꼴)

- 라이선스: **SIL Open Font License 1.1** (Copyright 2024 The Wanted Sans Project Authors, <https://github.com/wanteddev/wanted-sans>)
- npm 패키지 `wanted-sans`의 가변 글꼴(woff2, 한글 범위별 분할)을 빌드에 포함해 이 서비스가 직접 제공한다. 외부 글꼴 서버를 쓰지 않는다(DESIGN 4장).
- 라이선스 전문을 `apps/web/public/licenses/WantedSans-OFL.txt`로 함께 배포한다(배포 주소 `/licenses/WantedSans-OFL.txt`). 글꼴 파일은 고치지 않았다.

## 화면 라이브러리 (P4)

| 패키지 | 버전 | 라이선스 | 용도 |
|---|---|---|---|
| `react-router` | 8.5.5 | MIT | 화면 경로 |
| `@tanstack/react-query` | 5.108.9 | MIT | 서버 상태 캐시 |
| `recharts` | 3.11.3 | MIT | 추이 차트 |
| `react-is` | 19.3.1 | MIT | recharts가 요구하는 동반 의존성 |
| `@playwright/test` (개발용) | 1.66.1 | Apache-2.0 | 화면 자동 시험. 배포 빌드에 들어가지 않는다 |
| `@axe-core/playwright`, `axe-core` (개발용, P8) | 4.14.1 | MPL-2.0 | 접근성 자동 검사. 고치지 않고 그대로 쓰며 배포 빌드에 들어가지 않는다 |

## 서버 컨테이너 기본 이미지

| 이미지 | 용도 | 라이선스 |
|---|---|---|
| `python:3.13-slim` | api, worker | PSF License 외 (Debian 패키지 각자의 라이선스) |
| `ghcr.io/astral-sh/uv:0.13.10` | 빌드 중 의존성 설치에만 사용 | Apache-2.0 또는 MIT |
| `node:26-alpine` | 화면 빌드에만 사용 | MIT 외 |
| `nginx:stable-alpine` | web | BSD-2-Clause 외 |
| `postgres:17-alpine` | 저장소 | PostgreSQL License |
| `redis:8-alpine` | 작업 대기열 | RSALv2 / SSPLv1 / AGPLv3 중 선택. 수정하지 않고 내부에서만 실행한다. R2 전에 법률 검토 대상 |

## 자세 분류 모델 (P5)

### UI-PRMD 데이터

- 출처: A. Vakanski 외, "A Data Set of Human Body Movements for Physical Rehabilitation Exercises", *Data* 3(1):2, 2018. 저자 페이지 <https://www.idahofallshighered.org/vakanski/ui-prmd.html>
- **라이선스: Open Data Commons Public Domain Dedication and License (PDDL) 1.0**
- 받은 곳: 저자 페이지·논문과 연결된 Zenodo 사본(record 23104965). MD5를 확인했다(`Segmented Movements.zip` `7626dfdd0ceb3a7cebf9e1e0d0cb173f`, `Incorrect Segmented Movements.zip` `edce6554a6a295729a23f8209f50dea4`).
- 원본은 저장소에 커밋하지 않는다(`ml/data/`는 git 제외). 저장소에는 원본에서 만든 것만 있다: 공용 시험 예제 `tests/fixtures/features/feat-v1.json`(기록 5개의 관절 8개 좌표, 소수 3자리), 학습한 모델 묶음 `models/pose-classifier/v1/`.

### 학습·변환 도구 (개발용, `ml` 의존성 묶음)

서비스 컨테이너에는 들어가지 않는다. 학습과 ONNX 변환에만 쓴다.

| 패키지 | 버전 | 라이선스 |
|---|---|---|
| `torch` (CPU 빌드, PyTorch CPU 색인) | 2.16.0+cpu | BSD-3-Clause 외(패키지 메타데이터: Apache-2.0, BSD-2/3-Clause, MIT, Zlib 등 포함 구성 요소의 라이선스) |
| `lightgbm` | 4.7.0 | MIT |
| `scikit-learn` | 1.10.0 | BSD-3-Clause |
| `onnx` | 1.24.0 | Apache-2.0 |
| `onnxmltools` | 1.17.0 | Apache-2.0 |
| `skl2onnx` (onnxmltools 의존성) | 1.21.0 | Apache-2.0 |
| `numpy` | 2.5.5 | BSD-3-Clause 외 |
| `matplotlib` (뼈대 그림) | 3.11.2 | Matplotlib License(PSF 기반) |

### 서버 실행 (api 컨테이너)

| 패키지 | 버전 | 라이선스 | 용도 |
|---|---|---|---|
| `onnxruntime` | 1.32.0 | MIT | 섀도 모드 점수 계산 |
| `numpy` | 2.5.5 | BSD-3-Clause 외 | 특징 해독 |

## 쓰지 않는 데이터

- REHAB24-6 (CC BY-NC 4.0): **쓰지 않는다** (SPEC 3.3)
