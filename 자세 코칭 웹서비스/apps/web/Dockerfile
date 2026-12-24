# 화면 빌드 후 nginx로 제공한다. /api는 api 컨테이너로 넘긴다.
# 빌드 맥락은 저장소 루트다(운동 정의 exercises/를 화면과 서버가 함께 쓴다).
FROM node:26-alpine AS build
WORKDIR /src/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY exercises /src/exercises
# 시험 파일(src/**/*.test.ts)도 타입 검사를 하므로 시험용 관절 좌표 기록을 빌드 단계에만 넣는다. 최종 이미지에는 들어가지 않는다.
COPY tests/fixtures /src/tests/fixtures
COPY apps/web ./
# prebuild 단계가 MediaPipe 모델을 받아 SHA-256을 확인한다.
RUN npm run build

FROM nginx:stable-alpine
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/apps/web/dist /usr/share/nginx/html
EXPOSE 80
