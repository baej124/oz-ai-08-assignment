"""상용·로컬 LLM 공용 클라이언트: OpenAI 호환 /chat/completions(SPEC 12장).

어떤 이유로든 응답을 받지 못하면 LlmError(code)를 낸다. 호출하는 쪽은 템플릿으로 바꾼다.
API 키와 요청 본문은 로그에 남기지 않는다.
"""

from dataclasses import dataclass, field
from typing import Any

import httpx


class LlmError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class LlmClient:
    base_url: str
    model: str
    api_key: str | None = None
    timeout_s: float = 30.0
    # 시험에서 가짜 서버(httpx.MockTransport)를 넣는다.
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    async def complete(self, messages: list[dict[str, str]]) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        url = self.base_url.rstrip("/") + "/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s, transport=self.transport) as c:
                res = await c.post(url, json=body, headers=headers)
        except httpx.TimeoutException as e:
            raise LlmError("timeout") from e
        except httpx.HTTPError as e:
            raise LlmError("connection") from e
        if res.status_code != 200:
            raise LlmError(f"http_{res.status_code}")
        try:
            content = res.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LlmError("invalid_response") from e
        if not isinstance(content, str) or not content.strip():
            raise LlmError("invalid_response")
        return content
