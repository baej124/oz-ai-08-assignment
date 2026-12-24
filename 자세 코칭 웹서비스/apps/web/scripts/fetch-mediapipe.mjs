// MediaPipe WASM과 모델 파일을 public/mediapipe에 준비한다.
// - WASM: 잠금 파일로 고정된 npm 패키지에서 복사한다.
// - 모델: mediapipe-assets.json의 주소에서 받아 SHA-256을 확인한다. 다르면 종료 코드 1.
// 처음 받을 때만 `node scripts/fetch-mediapipe.mjs --pin`으로 해시를 기록한다.
import { createHash } from "node:crypto";
import { cp, mkdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const manifestPath = join(root, "mediapipe-assets.json");
const outDir = join(root, "public", "mediapipe");
const pin = process.argv.includes("--pin");

const sha256 = (buf) => createHash("sha256").update(buf).digest("hex");

async function copyWasm() {
  const src = join(root, "node_modules", "@mediapipe", "tasks-vision", "wasm");
  if (!existsSync(src)) throw new Error(`${src} 없음. 먼저 npm ci를 실행하세요.`);
  await rm(join(outDir, "wasm"), { recursive: true, force: true });
  await cp(src, join(outDir, "wasm"), { recursive: true });
  console.log("wasm: @mediapipe/tasks-vision 패키지에서 복사");
}

async function fetchModel(model) {
  const dest = join(outDir, "models", model.file);
  if (existsSync(dest) && model.sha256 && sha256(await readFile(dest)) === model.sha256) {
    console.log(`${model.file}: 해시 일치, 내려받기 생략`);
    return model;
  }
  const res = await fetch(model.url);
  if (!res.ok) throw new Error(`${model.file}: HTTP ${res.status}`);
  const buf = Buffer.from(await res.arrayBuffer());
  const actual = sha256(buf);
  if (model.sha256 !== actual) {
    if (!(pin && model.sha256 === null)) {
      throw new Error(`${model.file}: SHA-256 불일치 (기대 ${model.sha256}, 실제 ${actual})`);
    }
    console.log(`${model.file}: 해시 기록 ${actual}`);
  }
  await mkdir(dirname(dest), { recursive: true });
  await writeFile(`${dest}.part`, buf);
  await rename(`${dest}.part`, dest);
  console.log(`${model.file}: ${buf.length} bytes, sha256 ${actual}`);
  return { ...model, sha256: actual, bytes: buf.length };
}

const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
try {
  await copyWasm();
  const models = [];
  for (const m of manifest.models) models.push(await fetchModel(m));
  if (pin) {
    manifest.models = models;
    await writeFile(manifestPath, JSON.stringify(manifest, null, 2) + "\n");
  }
} catch (err) {
  console.error(String(err instanceof Error ? err.message : err));
  process.exit(1);
}
