"""Qwen provider client."""

from __future__ import annotations

from musegent.llm.openai_compatible import OpenAICompatibleClient


class QwenClient(OpenAICompatibleClient):
    """DashScope-compatible Qwen client."""

    def __init__(self, *, model: str, api_key: str, base_url: str, timeout: int = 30) -> None:
        super().__init__(
            provider="qwen",
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
        )
