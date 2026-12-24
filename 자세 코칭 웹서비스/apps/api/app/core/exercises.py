"""운동 정의 목록(서버용). 화면과 같은 YAML(exercises/)을 읽어, 저장할 때 범위와 안내 id를 검사한다.

판정 로직은 화면 엔진에 있다.
서버는 "이 운동에 있을 수 있는 값인가"만 확인한다(SPEC 11.4 측정값 조작).
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import yaml

from app.core.config import get_settings


@dataclass(frozen=True)
class ExerciseInfo:
    id: str
    version: int
    name: str
    view: Literal["side", "front"]
    unit: Literal["deg", "ratio"]
    reviewed: bool
    cue_ids: frozenset[str]
    safety_note: str
    aid: str | None = None
    # 안내 id → 회원에게 들려주는 문장(리포트 템플릿과 LLM 입력에 쓴다)
    cue_texts: tuple[tuple[str, str], ...] = ()

    def cue_text(self, cue_id: str) -> str:
        return dict(self.cue_texts).get(cue_id, cue_id)

    @property
    def peak_max(self) -> float:
        """반복 최대 이동량으로 있을 수 있는 가장 큰 값"""
        return 180.0 if self.unit == "deg" else 2.0


def _parse(raw: dict[str, object]) -> ExerciseInfo:
    rep = raw["rep"]
    rules = raw.get("rules") or []
    safety = raw.get("safety") or {}
    if not (isinstance(rep, dict) and isinstance(rules, list) and isinstance(safety, dict)):
        raise ValueError(f"운동 정의 형식이 다릅니다: {raw.get('id')}")
    return ExerciseInfo(
        id=str(raw["id"]),
        version=int(str(raw["version"])),
        name=str(raw["name"]),
        view="front" if raw["view"] == "front" else "side",
        unit="ratio" if "start_ratio" in rep else "deg",
        reviewed=bool(raw.get("reviewed", False)),
        cue_ids=frozenset(str(r["id"]) for r in rules if isinstance(r, dict)),
        safety_note=str(safety.get("note", "")),
        aid=str(safety["aid"]) if safety.get("aid") else None,
        cue_texts=tuple(
            (str(r["id"]), str(r.get("cue", ""))) for r in rules if isinstance(r, dict)
        ),
    )


@lru_cache
def load_exercises() -> dict[str, ExerciseInfo]:
    folder = get_settings().exercises_dir
    found: dict[str, ExerciseInfo] = {}
    for path in sorted(folder.glob("*.yaml")):
        info = _parse(yaml.safe_load(path.read_text("utf-8")))
        found[info.id] = info
    if not found:
        raise RuntimeError(f"운동 정의를 찾지 못했습니다: {folder}")
    return found
