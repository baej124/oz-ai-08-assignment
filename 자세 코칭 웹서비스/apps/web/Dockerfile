# 화면 빌드 후 nginx로 제공한다. /api는 api 컨테이너로 넘긴다.
FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# prebuild 단계가 MediaPipe 모델을 받아 SHA-256을 확인한다.
RUN npm run build

FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
