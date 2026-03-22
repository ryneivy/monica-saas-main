"""Simplified LiteLLM provider for Monica — chat-only, no tool calling."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from loguru import logger

# Global semaphore: limits total concurrent LLM calls across all users.
# Prevents API rate-limiting and memory spikes under load.
# Adjust based on your API plan's concurrency limit.
_llm_semaphore: asyncio.Semaphore | None = None
_MAX_CONCURRENT_LLM_CALLS = 500


def _get_semaphore() -> asyncio.Semaphore:
    global _llm_semaphore
    if _llm_semaphore is None:
        _llm_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_LLM_CALLS)
    return _llm_semaphore


def set_max_concurrent_llm_calls(n: int) -> None:
    """Override the default concurrency limit (call before server starts)."""
    global _llm_semaphore, _MAX_CONCURRENT_LLM_CALLS
    _MAX_CONCURRENT_LLM_CALLS = n
    _llm_semaphore = asyncio.Semaphore(n)


@dataclass
class LLMResponse:
    content: str | None
    finish_reason: str = "stop"
    usage: dict[str, int] = field(default_factory=dict)


class LiteLLMProvider:

    def __init__(
        self,
        api_key: str = "",
        api_base: str = "",
        default_model: str = "",
    ):
        import litellm
        litellm.suppress_debug_info = True
        litellm.drop_params = True

        self.api_key = api_key
        self.api_base = api_base or None
        self.default_model = self._resolve_model(default_model) if default_model else ""

    def _resolve_model(self, model: str) -> str:
        """Apply LiteLLM prefix if needed."""
        model_lower = model.lower()

        # Models that LiteLLM recognizes natively (no prefix needed)
        if any(kw in model_lower for kw in ("claude", "gpt", "anthropic/", "openai/")):
            return model

        # If user already included a prefix with /, trust it
        if "/" in model:
            return model

        # VolcEngine/Doubao: OpenAI-compatible, use openai/ prefix
        if any(kw in model_lower for kw in ("doubao", "volcengine", "ark")):
            return f"openai/{model}"

        # Auto-prefix table
        prefix_map = [
            (("deepseek",), "deepseek"),
            (("gemini",), "gemini"),
            (("moonshot", "kimi"), "moonshot"),
            (("qwen",), "dashscope"),
            (("glm",), "zai"),
            (("minimax",), "minimax"),
            (("groq",), "groq"),
        ]

        for keywords, prefix in prefix_map:
            if any(kw in model_lower for kw in keywords):
                return f"{prefix}/{model}"

        # If api_base is set, treat as OpenAI-compatible
        if self.api_base:
            return f"openai/{model}"

        return model

    async def chat(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        **kwargs,
    ) -> LLMResponse:
        import litellm

        resolved_model = self._resolve_model(model) if model else self.default_model
        max_tokens = max(1, max_tokens)

        call_kwargs: dict[str, Any] = {
            "model": resolved_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "api_key": self.api_key,
            **kwargs,
        }

        if self.api_base:
            call_kwargs["api_base"] = self.api_base

        sem = _get_semaphore()
        try:
            async with sem:
                resp = await litellm.acompletion(**call_kwargs)
            choice = resp.choices[0]
            usage = {}
            if hasattr(resp, "usage") and resp.usage:
                usage = {
                    "prompt_tokens": resp.usage.prompt_tokens,
                    "completion_tokens": resp.usage.completion_tokens,
                    "total_tokens": resp.usage.total_tokens,
                }
            return LLMResponse(
                content=choice.message.content,
                finish_reason=choice.finish_reason or "stop",
                usage=usage,
            )
        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            return LLMResponse(content=f"Error: {e}", finish_reason="error")
