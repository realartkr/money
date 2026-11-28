"""Claude API 호출 래퍼.

- 긴 글을 쓰므로 스트리밍으로 받아 타임아웃을 피한다.
- Claude가 요청을 거절하면 서버측 폴백(fallbacks="default")으로 다른 모델이 이어서 처리한다.
- 웹 검색 도구가 오래 돌면 pause_turn 으로 멈추는데, 이어서 다시 요청해 끝까지 받는다.
- 호출마다 대략적인 비용을 계산해 월 예산(UsageLedger)에 기록한다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from .config import LLMConfig
from .store import UsageLedger

# 1M 토큰당 USD (입력, 출력). 비용 추정용이며 실제 청구액과 조금 다를 수 있다.
PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
DEFAULT_PRICE = (8.0, 40.0)  # 모르는 모델이면 보수적으로 비싸게 잡는다
WEB_SEARCH_USD = 10.0 / 1000  # 검색 1회당
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_CONTINUATIONS = 4


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    sources: list[dict[str, str]] = field(default_factory=list)  # [{"url", "title"}]
    usd: float = 0.0
    model: str = ""

    def json(self) -> Any:
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as e:
            raise LLMError(f"Claude 응답을 JSON으로 읽지 못했습니다: {e}") from e


class LLM(Protocol):
    def generate(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict | None = None,
        web_search: bool = False,
        max_tokens: int = 32000,
    ) -> LLMResult: ...


def estimate_usd(model: str, usage: Any) -> float:
    price_in, price_out = PRICES.get(model, DEFAULT_PRICE)
    g = lambda name: getattr(usage, name, 0) or 0  # noqa: E731
    input_cost = (
        g("input_tokens") + g("cache_creation_input_tokens") * 1.25 + g("cache_read_input_tokens") * 0.1
    ) * price_in
    output_cost = g("output_tokens") * price_out
    searches = getattr(getattr(usage, "server_tool_use", None), "web_search_requests", 0) or 0
    return (input_cost + output_cost) / 1_000_000 + searches * WEB_SEARCH_USD


def _supports_server_fallback(model: str) -> bool:
    # Haiku 에는 서버측 폴백이 없다.
    return not model.startswith("claude-haiku")


class ClaudeLLM:
    def __init__(self, cfg: LLMConfig, ledger: UsageLedger, client: anthropic.Anthropic | None = None):
        self.cfg = cfg
        self.ledger = ledger
        self._client = client

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic()
        return self._client

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict | None = None,
        web_search: bool = False,
        max_tokens: int = 32000,
    ) -> LLMResult:
        self.ledger.ensure_budget(self.cfg.monthly_budget_usd)

        output_config: dict[str, Any] = {"effort": self.cfg.effort}
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}

        params: dict[str, Any] = {
            "model": self.cfg.model,
            "max_tokens": max_tokens,
            "system": system,
            "output_config": output_config,
        }
        if web_search:
            params["tools"] = [
                {
                    "type": "web_search_20260209",
                    "name": "web_search",
                    "max_uses": self.cfg.max_searches,
                    "user_location": {"type": "approximate", "country": "KR", "timezone": "Asia/Seoul"},
                }
            ]
        if self.cfg.fallbacks and _supports_server_fallback(self.cfg.model):
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"

        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        texts: list[str] = []
        sources: dict[str, str] = {}
        total_usd = 0.0
        served_by = self.cfg.model

        for _ in range(MAX_CONTINUATIONS):
            msg = self._call(messages, params)
            served_by = getattr(msg, "model", served_by) or served_by
            usd = estimate_usd(served_by, msg.usage)
            total_usd += usd
            self.ledger.add(usd)

            for block in msg.content:
                btype = getattr(block, "type", "")
                if btype == "text":
                    texts.append(block.text)
                elif btype == "web_search_tool_result":
                    content = getattr(block, "content", None)
                    if isinstance(content, list):  # 오류면 list 가 아니라 객체로 온다
                        for r in content:
                            url = getattr(r, "url", "")
                            if url:
                                sources.setdefault(url, getattr(r, "title", "") or "")

            if msg.stop_reason == "pause_turn":
                # 서버측 검색 루프가 쉬는 중. 받은 내용을 그대로 붙여 다시 요청하면 이어서 진행된다.
                messages.append({"role": "assistant", "content": msg.content})
                continue
            if msg.stop_reason == "refusal":
                details = getattr(msg, "stop_details", None)
                category = getattr(details, "category", None) if details else None
                raise LLMError(f"Claude가 이 요청을 거절했습니다 (분류: {category or '알 수 없음'}). 주제를 바꿔 보세요.")
            if msg.stop_reason == "max_tokens":
                raise LLMError("응답이 최대 길이에서 잘렸습니다. content.min_chars 를 줄이거나 다시 시도하세요.")
            break
        else:
            raise LLMError("웹 검색이 너무 오래 이어져 중단했습니다. llm.max_searches 를 줄여 보세요.")

        # 구조화 출력이면 마지막 text 블록이 JSON 이다. 일반 텍스트면 모두 이어 붙인다.
        text = texts[-1] if schema is not None and texts else "\n".join(texts)
        return LLMResult(
            text=text.strip(),
            sources=[{"url": u, "title": t} for u, t in sources.items()],
            usd=round(total_usd, 4),
            model=served_by,
        )

    def _call(self, messages: list[dict[str, Any]], params: dict[str, Any]):
        try:
            with self.client.beta.messages.stream(messages=messages, **params) as stream:
                return stream.get_final_message()
        except TypeError as e:
            # 인증 정보가 하나도 없으면 SDK가 요청을 만들기 전에 TypeError 를 낸다.
            if "authentication" in str(e).lower():
                raise LLMError(
                    "ANTHROPIC_API_KEY 가 설정되지 않았습니다. .env 파일이나 GitHub Secrets 에 넣어 주세요."
                ) from e
            raise
        except anthropic.AuthenticationError as e:
            raise LLMError("ANTHROPIC_API_KEY 가 없거나 올바르지 않습니다. .env 또는 GitHub Secrets 를 확인하세요.") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError(f"API 키에 권한이 없습니다: {e.message}") from e
        except anthropic.NotFoundError as e:
            raise LLMError(f"모델 이름을 확인하세요 (llm.model = {params['model']}): {e.message}") from e
        except anthropic.RateLimitError as e:
            raise LLMError("API 요청 한도를 넘었습니다. 잠시 후 다시 실행하세요.") from e
        except anthropic.BadRequestError as e:
            raise LLMError(f"잘못된 요청입니다: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API 오류 ({e.status_code}): {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Claude API 에 연결하지 못했습니다. 네트워크를 확인하세요.") from e
