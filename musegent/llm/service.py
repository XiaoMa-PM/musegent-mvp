"""High-level MuseGent LLM service with retry, fallback, and capture orchestration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from musegent.config import Config, config
from musegent.llm.client import LLMClient
from musegent.llm.exceptions import classify_exception
from musegent.llm.factory import build_client
from musegent.llm.fallback_policy import FallbackPolicy
from musegent.llm.prompts import (
    ACTION_SUGGESTION_PROMPT,
    CONTENT_UNDERSTANDING_PROMPT,
    CONTEXT_HYPOTHESIS_PROMPT,
    INTENT_GUESS_PROMPT,
    RELATION_EXTRACTION_PROMPT,
    SYSTEM_PROMPT,
)
from musegent.llm.retry_handler import RetryHandler
from musegent.llm.router import TaskType
from musegent.llm.settings import ResolvedLLMSettings, resolve_llm_settings


@dataclass(frozen=True)
class CaptureAnalysis:
    """Structured MuseGent capture result assembled from multiple LLM tasks."""

    summary: str
    why_saved: str
    context: str
    topics: list[str]
    actions: list[str]
    confidence: float

    def to_record_fields(self) -> dict[str, Any]:
        """Return fields ready to be stored in a Record."""
        return {
            "summary": self.summary,
            "why_saved": self.why_saved,
            "context": self.context,
            "topics": self.topics,
            "actions": self.actions,
            "confidence": self.confidence,
        }


class LLMService:
    """Unified LLM entrypoint for MuseGent Phase 2+."""

    def __init__(
        self,
        primary_client: LLMClient,
        *,
        primary_provider: str,
        fallback_client: LLMClient | None = None,
        fallback_provider: str | None = None,
        retry_handler: RetryHandler | None = None,
        fallback_policy: FallbackPolicy | None = None,
        timeout: int = 30,
    ) -> None:
        self.primary_client = primary_client
        self.primary_provider = primary_provider
        self.fallback_client = fallback_client
        self.fallback_provider = fallback_provider
        self.retry_handler = retry_handler or RetryHandler()
        self.fallback_policy = fallback_policy or FallbackPolicy()
        self.timeout = timeout

    @classmethod
    def from_config(cls, runtime_config: Config = config) -> "LLMService":
        """Build an LLM service from MuseGent config and saved settings."""
        settings = resolve_llm_settings(runtime_config)
        if settings is None:
            raise ValueError("LLM is not configured. Run `musegent connect` first.")
        return cls.from_resolved_settings(settings, runtime_config=runtime_config)

    @classmethod
    def from_resolved_settings(
        cls,
        settings: ResolvedLLMSettings,
        *,
        runtime_config: Config = config,
    ) -> "LLMService":
        """Build an LLM service from resolved settings."""
        primary = build_client(settings.primary, runtime_config)
        fallback = None if settings.fallback is None else build_client(settings.fallback, runtime_config)
        return cls(
            primary,
            primary_provider=settings.primary.provider,
            fallback_client=fallback,
            fallback_provider=None if settings.fallback is None else settings.fallback.provider,
            timeout=runtime_config.llm_timeout,
        )

    def content_understanding(self, text: str, link: str | None = None) -> dict[str, Any]:
        """Return a structured minimal summary."""
        prompt = CONTENT_UNDERSTANDING_PROMPT.format(text=text, link=link or "N/A")
        schema = {"summary": "", "confidence": 0.0}
        return self._structured_task(TaskType.CONTENT_UNDERSTANDING, prompt, schema)

    def intent_guess(self, text: str, link: str | None = None) -> dict[str, Any]:
        """Return a structured intent guess."""
        prompt = INTENT_GUESS_PROMPT.format(text=text, link=link or "N/A")
        schema = {"intent": "", "confidence": 0.0}
        return self._structured_task(TaskType.INTENT_GUESS, prompt, schema)

    def context_hypothesis(
        self,
        text: str,
        *,
        summary: str,
        intent: str,
        link: str | None = None,
    ) -> dict[str, Any]:
        """Infer the user's likely working context without over-claiming."""
        prompt = CONTEXT_HYPOTHESIS_PROMPT.format(
            text=text,
            summary=summary,
            intent=intent,
            link=link or "N/A",
        )
        schema = {"context": "", "confidence": 0.0}
        return self._structured_task(TaskType.CONTEXT_HYPOTHESIS, prompt, schema)

    def relation_extraction(
        self,
        text: str,
        *,
        summary: str,
        intent: str,
        link: str | None = None,
    ) -> dict[str, Any]:
        """Extract a few related topics useful for future recall."""
        prompt = RELATION_EXTRACTION_PROMPT.format(
            text=text,
            summary=summary,
            intent=intent,
            link=link or "N/A",
        )
        schema = {"topics": [], "confidence": 0.0}
        return self._structured_task(TaskType.RELATION_EXTRACTION, prompt, schema)

    def action_suggestion(
        self,
        text: str,
        *,
        summary: str,
        intent: str,
        context: str,
        link: str | None = None,
    ) -> dict[str, Any]:
        """Suggest lightweight next actions rooted in the captured content."""
        prompt = ACTION_SUGGESTION_PROMPT.format(
            text=text,
            summary=summary,
            intent=intent,
            context=context,
            link=link or "N/A",
        )
        schema = {"actions": [], "confidence": 0.0}
        return self._structured_task(TaskType.ACTION_SUGGESTION, prompt, schema)

    async def capture(self, text: str, link: str | None = None) -> CaptureAnalysis:
        """Run MuseGent's MVP capture chain and normalize the result.

        The first two steps (content understanding + intent guess) run
        concurrently via asyncio.gather since they are fully independent.
        Subsequent steps execute sequentially as each depends on prior output.
        """
        # Run first two steps concurrently — both use only (text, link)
        content_raw, intent_raw = await asyncio.gather(
            asyncio.to_thread(self.content_understanding, text, link),
            asyncio.to_thread(self.intent_guess, text, link),
        )

        # Extract once — used in multiple downstream calls
        summary = str(content_raw.get("summary", "")).strip()
        intent_str = str(intent_raw.get("intent", "")).strip()

        # Remaining three steps run sequentially (each depends on summary + intent_str)
        context = await asyncio.to_thread(
            self.context_hypothesis, text, summary=summary, intent=intent_str, link=link,
        )
        context_str = str(context.get("context", "")).strip()

        relations = await asyncio.to_thread(
            self.relation_extraction, text, summary=summary, intent=intent_str, link=link,
        )
        actions = await asyncio.to_thread(
            self.action_suggestion,
            text,
            summary=summary,
            intent=intent_str,
            context=context_str,
            link=link,
        )

        return CaptureAnalysis(
            summary=summary,
            why_saved=intent_str,
            context=context_str,
            topics=_normalize_string_list(relations.get("topics")),
            actions=_normalize_string_list(actions.get("actions")),
            confidence=min(
                _normalize_confidence(content_raw.get("confidence")),
                _normalize_confidence(intent_raw.get("confidence")),
                _normalize_confidence(context.get("confidence")),
                _normalize_confidence(relations.get("confidence")),
                _normalize_confidence(actions.get("confidence")),
            ),
        )

    def _structured_task(
        self,
        task_type: TaskType,
        prompt: str,
        schema: dict[str, Any],
    ) -> dict[str, Any]:
        return self._call_with_fallback(
            task_type=task_type,
            invoke=lambda client: client.structured_output(
                prompt,
                schema,
                timeout=self.timeout,
                system_prompt=SYSTEM_PROMPT,
            ),
        )

    def _call_with_fallback(
        self,
        *,
        task_type: TaskType,
        invoke,
    ) -> dict[str, Any]:
        try:
            return self.retry_handler.execute(lambda: invoke(self.primary_client))
        except Exception as exc:  # noqa: BLE001
            primary_error = classify_exception(exc)
            if self.fallback_client is None or not self.fallback_policy.should_fallback(primary_error):
                raise primary_error

        return self.retry_handler.execute(lambda: invoke(self.fallback_client))


def _normalize_confidence(value: Any) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(1.0, max(0.0, confidence))


def _normalize_string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [item for item in (_clean_string(item) for item in value) if item]
    if isinstance(value, str):
        chunks = value.replace(";", ",").split(",")
        return [item for item in (_clean_string(chunk) for chunk in chunks) if item]
    return []


def _clean_string(value: Any) -> str:
    text = str(value).strip()
    return text.lstrip("-*0123456789. ").strip()
