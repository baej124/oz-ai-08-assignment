// 시험에서 실제 운동 정의 YAML을 쓴다. 엔진 본체는 YAML을 읽지 않는다.
import { parse } from "yaml";
import { parseExerciseDefinition, type ExerciseDefinition } from "../definition";
import kneeRaise from "@exercises/knee_raise.yaml?raw";
import legRaise from "@exercises/leg_raise.yaml?raw";
import sideLunge from "@exercises/side_lunge.yaml?raw";
import sitToStand from "@exercises/sit_to_stand.yaml?raw";
import splitLunge from "@exercises/split_lunge.yaml?raw";
import squat from "@exercises/squat.yaml?raw";

const RAW = {
  squat,
  sit_to_stand: sitToStand,
  split_lunge: splitLunge,
  side_lunge: sideLunge,
  knee_raise: kneeRaise,
  leg_raise: legRaise,
} as const;

export type ExerciseId = keyof typeof RAW;

export function loadDefinition(id: ExerciseId): ExerciseDefinition {
  return parseExerciseDefinition(parse(RAW[id]));
}
