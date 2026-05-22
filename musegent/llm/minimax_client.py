"""MiniMax provider client."""

from __future__ import annotations

from musegent.llm.openai_compatible import OpenAICompatibleClient


class MiniMaxClient(OpenAICompatibleClient):
    """OpenAI-compatible MiniMax client."""

    def __init__(self, *, model: str, api_key: str, base_url: str, timeout: int = 30) -> None:
        super().__init__(
            provider="minimax",
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
        )
