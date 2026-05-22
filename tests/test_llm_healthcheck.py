"""Tests for MuseGent LLM healthcheck support."""

from __future__ import annotations

from musegent.llm.client import LLMClient
from musegent.llm.healthcheck import LLMHealthcheck
from musegent.llm.settings import ResolvedLLMSettings, ResolvedModelSelection


class HealthyClient(LLMClient):
    """Fake client that returns an OK health payload."""

    @property
    def name(self) -> str:
        return "healthy-model"

    def complete(self, prompt: str, **kwargs):  # noqa: ANN001
        return "ok"

    async def acomplete(self, prompt: str, **kwargs):  # noqa: ANN001
        return "ok"

    def structured_output(self, prompt: str, schema: dict, **kwargs):  # noqa: ANN001
        return {"status": "ok"}

    def count_tokens(self, text: str) -> int:
        return 1


class BrokenClient(LLMClient):
    """Fake client that fails the health probe."""

    @property
    def name(self) -> str:
        return "broken-model"

    def complete(self, prompt: str, **kwargs):  # noqa: ANN001
        raise RuntimeError("connection timeout")

    async def acomplete(self, prompt: str, **kwargs):  # noqa: ANN001
        return self.complete(prompt, **kwargs)

    def structured_output(self, prompt: str, schema: dict, **kwargs):  # noqa: ANN001
        raise RuntimeError("connection timeout")

    def count_tokens(self, text: str) -> int:
        return 1


def test_healthcheck_marks_ready_selection_as_ok(monkeypatch):
    """A healthy provider should pass healthcheck."""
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
    )
    monkeypatch.setattr("musegent.llm.healthcheck.build_client", lambda selection, runtime_config: HealthyClient())

    report = LLMHealthcheck(settings).run()

    assert report.ok is True
    assert report.checks[0].role == "primary"
    assert report.checks[0].ok is True
    assert report.checks[0].error is None


def test_healthcheck_reports_not_ready_without_calling_provider():
    """A not-ready selection should fail before any provider call is made."""
    settings = ResolvedLLMSettings(
        path="memory",  # type: ignore[arg-type]
        primary=ResolvedModelSelection(
            provider="qwen",
            provider_title="Qwen",
            model="qwen-plus",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            api_key_env="QWEN_API_KEY",
            api_key_present=False,
            ready=False,
        ),
    )

    report = LLMHealthcheck(settings).run()

    assert report.ok is False
    assert report.checks[0].ready is False
    assert "Config is not ready" in str(report.checks[0].error)


def test_healthcheck_reports_provider_failure(monkeypatch):
    """Provider connectivity failures should be surfaced in the report."""
    settings = ResolvedLLMSettings(
        path="memory",  # type: ignore[arg-type]
        primary=ResolvedModelSelection(
            provider="minimax",
            provider_title="MiniMax",
            model="MiniMax-M2.7",
            base_url="https://api.minimaxi.com/v1",
            api_key_env="MINIMAX_API_KEY",
            api_key_present=True,
            ready=True,
        ),
    )
    monkeypatch.setattr("musegent.llm.healthcheck.build_client", lambda selection, runtime_config: BrokenClient())

    report = LLMHealthcheck(settings).run()

    assert report.ok is False
    assert report.checks[0].ok is False
    assert "timeout" in str(report.checks[0].error)
