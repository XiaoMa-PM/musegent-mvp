"""GLM provider client."""

from __future__ import annotations

from musegent.llm.openai_compatible import OpenAICompatibleClient


class GLMClient(OpenAICompatibleClient):
    """Zhipu GLM client using its OpenAI-compatible endpoint."""

    def __init__(self, *, model: str, api_key: str, base_url: str, timeout: int = 30) -> None:
        super().__init__(
            provider="glm",
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
        )
