from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from groq import APIConnectionError, APIStatusError, APITimeoutError, AsyncGroq, RateLimitError

from app.config import get_settings


class LLMNotConfiguredError(Exception):
    """Raised when GROQ_API_KEY is not configured."""


@dataclass
class ToolCallSpec:
    id: str
    name: str
    arguments: str


@dataclass
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCallSpec] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""


# Reference pricing (USD per 1M tokens) for rough cost estimation in evals.
_MODEL_PRICING_PER_M: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.15, 0.75),
    "openai/gpt-oss-20b": (0.075, 0.30),
    "qwen/qwen3.8-27b": (0.29, 0.59),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_rate, out_rate = _MODEL_PRICING_PER_M.get(model, (0.15, 0.75))
    return (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0


class GroqLLMClient:
    """Thin wrapper over the official Groq Python SDK with retries and timeouts."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.groq_api_key
        self.model = model or settings.groq_model
        self.timeout_seconds = timeout_seconds or settings.groq_timeout_seconds
        self.max_retries = max_retries if max_retries is not None else settings.groq_max_retries
        self._client: AsyncGroq | None = None

    def _get_client(self) -> AsyncGroq:
        if not self.api_key:
            raise LLMNotConfiguredError(
                "GROQ_API_KEY is not configured. Add it to your .env file to enable live AI chat."
            )
        if self._client is None:
            self._client = AsyncGroq(api_key=self.api_key, timeout=self.timeout_seconds)
        return self._client

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        client = self._get_client()
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = await client.chat.completions.create(
                    model=self.model,
                    messages=messages,  # type: ignore[arg-type]
                    tools=tools,  # type: ignore[arg-type]
                    tool_choice="auto",
                    temperature=0.1,
                )
                msg = resp.choices[0].message
                tcs: list[ToolCallSpec] = []
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tcs.append(
                            ToolCallSpec(
                                id=tc.id,
                                name=tc.function.name,
                                arguments=tc.function.arguments or "{}",
                            )
                        )
                usage = getattr(resp, "usage", None)
                return LLMResponse(
                    content=msg.content,
                    tool_calls=tcs,
                    prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                    completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
                    model=getattr(resp, "model", self.model) or self.model,
                )
            except (RateLimitError, APITimeoutError, APIConnectionError) as exc:
                last_err = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError(f"Groq API temporarily unavailable: {exc}") from exc
            except APIStatusError as exc:
                raise RuntimeError(f"Groq API error ({exc.status_code}): {exc.message}") from exc
        raise RuntimeError(f"Groq API call failed: {last_err}")
