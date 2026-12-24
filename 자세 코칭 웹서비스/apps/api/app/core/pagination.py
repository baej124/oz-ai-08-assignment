"""커서 방식 목록(SPEC 10). 커서는 마지막 항목의 정렬 값을 담은 불투명 문자열이다."""

import base64
import json
from typing import Any

from fastapi import Query

from app.core.errors import AppError

MAX_LIMIT = 100


def encode_cursor(*values: Any) -> str:
    return base64.urlsafe_b64encode(json.dumps([str(v) for v in values]).encode()).decode()


def decode_cursor(cursor: str, n: int) -> list[str]:
    try:
        values = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except ValueError as exc:
        raise AppError(422, "invalid_cursor") from exc
    if (
        not isinstance(values, list)
        or len(values) != n
        or not all(isinstance(v, str) for v in values)
    ):
        raise AppError(422, "invalid_cursor")
    return values


class Page:
    def __init__(
        self,
        cursor: str | None = Query(default=None, max_length=512),
        limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    ) -> None:
        self.cursor = cursor
        self.limit = limit
