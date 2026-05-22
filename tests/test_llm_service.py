"""Tests for the runnable MuseGent LLM service."""

from __future__ import annotations

import asyncio
from collections import deque

from musegent.llm.anthropic_client import AnthropicClient
from musegent.llm.client import LLMClient
from musegent.llm.exceptions import ErrorType, LLMError
from musegent.llm.factory import build_client
from musegent.llm.glm_client import GLMClient
from musegent.llm.local_client import LocalClient
from musegent.llm.openai_client import OpenAIClient
from musegent.llm.registry import provider_registry
from musegent.llm.service import LLMService
from musegent.llm.settings import ResolvedLLMSettings, ResolvedModelSelection


class FakeClient(LLMClient):
    """Tiny fake client for direct service tests."""

    def __init__(self, output=None, error: Exception | None = None) -> None:
        self.output = output or {}
        self.error = error

    @property
    def name(self) -> str:
        return "fake-model"

    def complete(self, prompt: str, **kwargs):  # noqa: ANN001
        if self.error:
            raise self.error
        return "ok"

    async def acomplete(self, prompt: str, **kwargs):  # noqa: ANN001
        return self.complete(prompt, **kwargs)

    def structured_output(self, prompt: str, schema: dict, **kwargs):  # noqa: ANN001
        if self.error:
            raise self.error
        return self.output

    def count_tokens(self, text: str) -> int:
        return 1


class SequenceClient(LLMClient):
    """Fake client that returns a sequence of structured outputs."""

    def __init__(self, outputs: list[dict]) -> None:
        self.outputs = deque(outputs)

    @property
    def name(self) -> str:
        return "sequence-model"

    def complete(self, prompt: str, **kwargs):  # noqa: ANN001
        return "ok"

    async def acomplete(self, prompt: str, **kwargs):  # noqa: ANN001
        return "ok"

    def structured_output(self, prompt: str, schema: dict, **kwargs):  # noqa: ANN001
        return self.outputs.popleft()

    def count_tokens(self, text: str) -> int:
        return 1


def test_registry_now_exposes_default_base_urls():
    """Every implemented provider should ship with a practical default base URL."""
    for provider in ["anthropic", "openai", "qwen", "minimax", "glm", "local"]:
        assert provider_registry.get(provider).default_base_url is not None


def test_llm_service_uses_primary_client_when_successful():
    """Primary client output should be returned directly on success."""
    service = LLMService(
        FakeClient({"summary": "agent skill", "confidence": 0.91}),
        primary_provider="qwen",
    )

    result = service.content_understanding("Saw a strong agent skill design today.")

    assert result["summary"] == "agent skill"
    assert result["confidence"] == 0.91


def test_llm_service_falls_back_when_primary_fails():
    """Retry/fallback should use the second model when the primary fails."""
    service = LLMService(
        FakeClient(error=LLMError(ErrorType.TIMEOUT, "primary timeout", retryable=True)),
        primary_provider="qwen",
        fallback_client=FakeClient({"intent": "evaluate a new implementation path", "confidence": 0.76}),
        fallback_provider="minimax",
    )

    result = service.intent_guess("Saw a strong agent skill design today.")

    assert result["intent"] == "evaluate a new implementation path"
    assert result["confidence"] == 0.76


def test_llm_service_capture_runs_full_five_step_pipeline():
    """Capture should aggregate the full structured enrichment chain."""
    service = LLMService(
        SequenceClient(
            [
                {"summary": "MuseGent Phase 2 agent skill plan", "confidence": 0.91},
                {"intent": "save a design direction for implementation", "confidence": 0.86},
                {"context": "working on MuseGent Phase 2 delivery", "confidence": 0.8},
                {"topics": ["agent skill", "LLM routing"], "confidence": 0.72},
                {"actions": "prototype routing, compare with current CLI", "confidence": 0.69},
            ]
        ),
        primary_provider="qwen",
    )

    result = asyncio.run(service.capture("Saw a strong agent skill design that fits MuseGent Phase 2."))

    assert result.summary == "MuseGent Phase 2 agent skill plan"
    assert result.why_saved == "save a design direction for implementation"
    assert result.context == "working on MuseGent Phase 2 delivery"
    assert result.topics == ["agent skill", "LLM routing"]
    assert result.actions == ["prototype routing", "compare with current CLI"]
    assert result.confidence == 0.69


def test_build_client_supports_all_runtime_providers(monkeypatch):
    """Client factory should instantiate every implemented provider."""
    monkeypatch.setattr("musegent.config.config.anthropic_api_key", "anthropic-key")
    monkeypatch.setattr("musegent.config.config.openai_api_key", "openai-key")
    monkeypatch.setattr("musegent.config.config.qwen_api_key", "qwen-key")
    monkeypatch.setattr("musegent.config.config.minimax_api_key", "minimax-key")
    monkeypatch.setattr("musegent.config.config.glm_api_key", "glm-key")
    monkeypatch.setattr("musegent.config.config.local_llm_api_key", None)
    monkeypatch.setattr("musegent.config.config.local_llm_base_url", "http://127.0.0.1:11434/v1")

    anthropic = build_client(
        ResolvedModelSelection(
            provider="anthropic",
            provider_title="Claude",
            model="claude-sonnet-4-20250514",
            base_url="https://api.anthropic.com",
            api_key_env="ANTHROPIC_API_KEY",
            api_key_present=True,
            ready=True,
        )
    )
    openai = build_client(
        ResolvedModelSelection(
            provider="openai",
            provider_title="GPT",
            model="gpt-4.1-mini",
            base_url="https://api.openai.com/v1",
            api_key_env="OPENAI_API_KEY",
            api_key_present=True,
            ready=True,
        )
    )
    qwen = build_client(
        ResolvedModelSelection(
            provider="qwen",
            provider_title="Qwen",
            model="qwen-plus",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            api_key_env="QWEN_API_KEY",
            api_key_present=True,
            ready=True,
        )
    )
    minimax = build_client(
        ResolvedModelSelection(
            provider="minimax",
            provider_title="MiniMax",
            model="MiniMax-M2.7",
            base_url="https://api.minimaxi.com/v1",
            api_key_env="MINIMAX_API_KEY",
            api_key_present=True,
            ready=True,
        )
    )
    glm = build_client(
        ResolvedModelSelection(
            provider="glm",
            provider_title="GLM",
            model="glm-4.5-air",
            base_url="https://open.bigmodel.cn/api/paas/v4",
            api_key_env="GLM_API_KEY",
            api_key_present=True,
            ready=True,
        )
    )
    local = build_client(
        ResolvedModelSelection(
            provider="local",
            provider_title="Local",
            model="qwen2.5:14b-instruct",
            base_url="http://127.0.0.1:11434/v1",
            api_key_env="LOCAL_LLM_API_KEY",
            api_key_present=False,
            ready=True,
        )
    )

    assert isinstance(anthropic, AnthropicClient)
    assert isinstance(openai, OpenAIClient)
    assert qwen.name == "qwen-plus"
    assert minimax.name == "MiniMax-M2.7"
    assert isinstance(glm, GLMClient)
    assert isinstance(local, LocalClient)


def test_llm_service_builds_from_resolved_settings(monkeypatch):
    """Resolved config should build a runnable service with primary/fallback clients."""
    monkeypatch.setattr("musegent.config.config.qwen_api_key", "qwen-key")
    monkeypatch.setattr("musegent.config.config.minimax_api_key", "minimax-key")

    settings = ResolvedLLMSettings(
        path="memory",  # type: ignore[arg-type]
        primary=ResolvedModelSelection(
            provider="qwen",
            provider_title="Qwen",
            model="qwen-plus",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            api_key_env="QWEN_API_KEY",
            api_key_present=True,
            ready=True,
        ),
        fallback=ResolvedModelSelection(
            provider="minimax",
            provider_title="MiniMax",
            model="MiniMax-M2.7",
            base_url="https://api.minimaxi.com/v1",
            api_key_env="MINIMAX_API_KEY",
            api_key_present=True,
            ready=True,
        ),
    )

    service = LLMService.from_resolved_settings(settings)

    assert service.primary_provider == "qwen"
    assert service.fallback_provider == "minimax"
