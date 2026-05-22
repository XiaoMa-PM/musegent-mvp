"""Provider-neutral LLM client abstractions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LLMClient(ABC):
    """Base interface that every provider adapter must implement."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the configured model name."""

    @abstractmethod
    def complete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs: Any,
    ) -> str:
        """Generate plain-text output."""

    @abstractmethod
    async def acomplete(
        self,
        prompt: str,
        *,
        max_tokens: int = 1024,
        temperature: float = 0.0,
        timeout: int = 10,
        **kwargs: Any,
    ) -> str:
        """Generate plain-text output asynchronously."""

    @abstractmethod
    def structured_output(
        self,
        prompt: str,
        schema: dict[str, Any],
        *,
        max_tokens: int = 1024,
        timeout: int = 10,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Generate structured JSON-compatible output."""

    def count_tokens(self, text: str) -> int:
        """Estimate or count the token usage for the given text.

        Default implementation uses a character heuristic.
        Providers with native token counting should override this.
        """
        return max(1, len(text) // 4)
