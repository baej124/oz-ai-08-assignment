// 운동 정의 YAML(저장소 루트 exercises/)을 빌드에 포함하고, 불러올 때 검사한다.
// 정의가 잘못되면 앱을 시작할 때 오류가 난다.
import { parse } from "yaml";
import { parseExerciseDefinition, type ExerciseDefinition } from "../engine/definition";

const files = import.meta.glob<string>("@exercises/*.yaml", { query: "?raw", import: "default", eager: true });

function load(): ReadonlyMap<string, ExerciseDefinition> {
  // glob은 찾지 못해도 오류를 내지 않으므로 직접 확인한다(빌드 맥락에서 exercises/가 빠진 경우).
  if (Object.keys(files).length === 0) throw new Error("운동 정의 YAML을 찾지 못했습니다(exercises/).");
  const out = new Map<string, ExerciseDefinition>();
  for (const [path, text] of Object.entries(files)) {
    const def = parseExerciseDefinition(parse(text));
    const stem = path.split("/").pop()?.replace(/\.yaml$/, "");
    if (stem !== def.id) throw new Error(`${path}: 파일 이름과 id(${def.id})가 다릅니다.`);
    out.set(def.id, def);
  }
  return out;
}

export const EXERCISES: ReadonlyMap<string, ExerciseDefinition> = load();

export function getExercise(id: string): ExerciseDefinition {
  const def = EXERCISES.get(id);
  if (!def) throw new Error(`운동 정의가 없습니다: ${id}`);
  return def;
}
