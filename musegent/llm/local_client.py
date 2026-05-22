"""Local OpenAI-compatible provider client."""

from __future__ import annotations

from musegent.llm.openai_compatible import OpenAICompatibleClient


class LocalClient(OpenAICompatibleClient):
    """Client for local OpenAI-compatible servers such as Ollama or LM Studio."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        base_url: str,
        timeout: int = 30,
    ) -> None:
        super().__init__(
            provider="local",
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
        )
