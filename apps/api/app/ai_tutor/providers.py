"""AI provider abstraction. Keys stay on the server. Nothing here simulates AI unless AI_PROVIDER=mock in development,
and the mock labels every reply as a mock."""
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import settings


class ProviderError(Exception):
    pass


@dataclass
class AIResult:
    text: str
    input_tokens: int
    output_tokens: int


class AIProvider(Protocol):
    name: str
    model: str
    def complete(self, system: str, messages: list[dict]) -> AIResult: ...


class AnthropicProvider:
    name = "anthropic"
    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        self.api_key, self.model, self.client = api_key, model, client or httpx.Client(timeout=30)

    def complete(self, system: str, messages: list[dict]) -> AIResult:
        try:
            r = self.client.post(
                self.URL,
                headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": self.model, "max_tokens": 700, "system": system, "messages": messages},
            )
        except httpx.HTTPError as e:
            raise ProviderError("provider unreachable") from e
        if r.status_code != 200:
            raise ProviderError(f"provider returned {r.status_code}")
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        u = data.get("usage", {})
        return AIResult(text, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0)))


class MockProvider:
    """Development only. Never selectable in production."""
    name, model = "mock", "mock"

    def complete(self, system: str, messages: list[dict]) -> AIResult:
        last = re.sub(r"</?learner_message>", "", messages[-1]["content"]).strip() if messages else ""
        return AIResult(f"[MOCK AI, development only, not a real tutor] You wrote: {last[:200]}", len(system) // 4, 20)


def get_provider() -> AIProvider | None:
    if not settings.ai_available:
        return None
    if settings.ai_provider == "anthropic":
        return AnthropicProvider(settings.ai_api_key, settings.ai_model)
    return MockProvider()


def estimate_cost(input_tokens: int, output_tokens: int) -> float | None:
    if settings.ai_price_in_per_mtok is None or settings.ai_price_out_per_mtok is None:
        return None
    return round(input_tokens * settings.ai_price_in_per_mtok / 1e6 + output_tokens * settings.ai_price_out_per_mtok / 1e6, 6)
