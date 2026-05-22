"""Tests for CLI capture after wiring MuseGent add into the LLM capture pipeline."""

from __future__ import annotations

import importlib

from typer.testing import CliRunner

from musegent.cli import app
from musegent.core.data import CaptureResult
from musegent.storage.record_store import RecordStatus, RecordStore

runner = CliRunner()
cli_app_module = importlib.import_module("musegent.cli.app")


class FakeOrchestrator:
    """Fake orchestrator for CLI AI tests."""

    async def capture(self, text: str, link: str | None = None) -> CaptureResult:
        return CaptureResult(
            summary="AI summary",
            why_saved="AI intent",
            context="AI context",
            topics=["topic a", "topic b"],
            actions=["action a"],
            confidence=0.8,
        )


class BrokenOrchestrator:
    """Simulate LLM failures while keeping capture resilient."""

    async def capture(self, text: str, link: str | None = None) -> CaptureResult:
        raise RuntimeError("provider timeout")


def test_cli_add_persists_full_ai_fields(tmp_path, monkeypatch):
    """`musegent add` should store enriched fields when LLM succeeds."""
    db_path = tmp_path / "ai.db"
    monkeypatch.setattr("musegent.config.config.db_path", db_path)
    monkeypatch.setattr(cli_app_module, "Orchestrator", FakeOrchestrator)
    # Reset the module-level cache so the patched Orchestrator is used
    monkeypatch.setattr(cli_app_module, "_orchestrator", None)

    result = runner.invoke(app, ["add", "AI capture test"])

    assert result.exit_code == 0
    assert "AI enrichment applied." in result.stdout
    assert "AI summary" in result.stdout
    assert "AI intent" in result.stdout
    assert "AI context" in result.stdout
    assert "topic a, topic b" in result.stdout
    assert "action a" in result.stdout

    store = RecordStore()
    records = store.list_records(limit=1)
    assert records[0].summary == "AI summary"
    assert records[0].why_saved == "AI intent"
    assert records[0].context == "AI context"
    assert records[0].topics == ["topic a", "topic b"]
    assert records[0].actions == ["action a"]
    assert records[0].status == "confirmed"


def test_cli_add_falls_back_to_raw_record_when_ai_fails(tmp_path, monkeypatch):
    """Raw content should still be stored when AI analysis fails."""
    db_path = tmp_path / "fallback.db"
    monkeypatch.setattr("musegent.config.config.db_path", db_path)
    monkeypatch.setattr(cli_app_module, "Orchestrator", BrokenOrchestrator)
    # Reset the module-level cache so the patched Orchestrator is used
    monkeypatch.setattr(cli_app_module, "_orchestrator", None)

    result = runner.invoke(app, ["add", "Fallback capture test"])

    assert result.exit_code == 0
    assert "Saved original content, but AI analysis was unavailable." in result.stdout

    store = RecordStore()
    records = store.list_records(limit=1)
    assert records[0].content == "Fallback capture test"
    assert records[0].summary is None
    assert records[0].context is None
    assert records[0].topics == []
    assert records[0].actions == []
    assert records[0].status == RecordStatus.FAILED
