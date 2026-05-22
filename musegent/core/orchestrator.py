"""MuseGent Core Orchestrator — 5-step cognitive capture pipeline.

Layer responsibility (per PROJECT_RULES.md §4.1):
  - Core: cognitive processing & storage logic
  - LLM: model routing, vendor auth, fallback, retry

This module owns the capture pipeline orchestration. It delegates
LLM calls to LLMService but owns the step sequencing and result
normalization that constitute MuseGent's cognitive flow.
"""

from __future__ import annotations

import asyncio
from musegent.config import config
from musegent.core.data import CaptureResult
from musegent.llm.service import LLMService


class Orchestrator:
    """Orchestrates the 5-step AI capture pipeline.

    MuseGent's cognitive capture flow:
        Content Understanding
      → Intent Guess
      → Context Hypothesis
      → Relation Extraction
      → Action Suggestion

    Each step is executed via LLMService. The orchestrator holds no
    LLM client state itself — it builds a fresh LLMService per
    instance from the shared config, matching the runtime config
    set by the user via ``musegent connect``.
    """

    def __init__(self, llm_service: LLMService | None = None) -> None:
        """Initialize the orchestrator.

        Args:
            llm_service: Optional LLM service instance. If not provided,
                one is built from the shared config on first capture.
        """
        self._llm_service = llm_service

    async def capture(self, text: str, link: str | None = None) -> CaptureResult:
        """Run the full 5-step capture pipeline.

        The first two steps run concurrently. The remaining three run
        sequentially as each depends on the prior output.

        Args:
            text: Raw user input to capture.
            link: Optional source URL.

        Returns:
            CaptureResult with 5 structured fields.

        Raises:
            LLMError: If the LLM service is unavailable or misconfigured.
            ValueError: If LLM is not configured (run ``musegent connect`` first).
        """
        llm = self._get_llm_service()
        analysis = await llm.capture(text, link)

        return CaptureResult(
            summary=analysis.summary,
            why_saved=analysis.why_saved,
            context=analysis.context,
            topics=analysis.topics,
            actions=analysis.actions,
            confidence=analysis.confidence,
        )

    def _get_llm_service(self) -> LLMService:
        """Lazily build or return the LLM service.

        If from_config() fails (e.g. LLM not configured), the cached None
        is cleared so the next call retries — allowing recovery if the user
        runs ``musegent connect`` between captures.
        """
        if self._llm_service is None:
            try:
                self._llm_service = LLMService.from_config(config)
            except ValueError:
                self._llm_service = None
                raise
        return self._llm_service


async def capture(text: str, link: str | None = None) -> CaptureResult:
    """Convenience async function — build a default orchestrator and capture.

    Args:
        text: Raw user input to capture.
        link: Optional source URL.

    Returns:
        CaptureResult with 5 structured fields.
    """
    return await Orchestrator().capture(text, link)
