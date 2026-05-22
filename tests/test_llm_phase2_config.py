"""Tests for Phase 2 LLM configuration foundations."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from musegent.cli import app
from musegent.llm.registry import provider_registry
from musegent.llm.settings import (
    LLMSettings,
    LLMSettingsStore,
    build_selection,
    resolve_llm_settings,
)

runner = CliRunner()


def _clear_runtime_llm_overrides(monkeypatch) -> None:
    """Ensure tests are not affected by the developer's local .env selections."""
    monkeypatch.setattr("musegent.config.config.llm_provider", None)
    monkeypatch.setattr("musegent.config.config.llm_model", None)
    monkeypatch.setattr("musegent.config.config.llm_fallback_provider", None)
    monkeypatch.setattr("musegent.config.config.llm_fallback_model", None)
    monkeypatch.setattr("musegent.config.config.llm_base_url", None)


def test_provider_registry_covers_all_documented_providers():
    """Provider registry should include every Phase 2 provider."""
    assert provider_registry.keys() == [
        "anthropic",
        "openai",
        "qwen",
        "minimax",
        "glm",
        "local",
    ]


def test_llm_settings_store_round_trip(tmp_path, monkeypatch):
    """Persisted primary/fallback settings should round-trip cleanly."""
    _clear_runtime_llm_overrides(monkeypatch)
    config_path = tmp_path / "musegent-config.toml"
    monkeypatch.setattr("musegent.config.config.llm_config_path_override", config_path)

    store = LLMSettingsStore()
    saved = LLMSettings(
        primary=build_selection("anthropic", "claude-sonnet-4-20250514"),
        fallback=build_selection("local", "qwen2.5:14b", "http://127.0.0.1:11434/v1"),
    )

    path = store.save(saved)
    loaded = store.load()

    assert path == config_path
    assert loaded == saved


def test_resolve_llm_settings_marks_credentials_ready(tmp_path, monkeypatch):
    """Resolved config should reflect API key readiness from env vars."""
    _clear_runtime_llm_overrides(monkeypatch)
    config_path = tmp_path / "llm.toml"
    monkeypatch.setattr("musegent.config.config.llm_config_path_override", config_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    store = LLMSettingsStore()
    store.save(LLMSettings(primary=build_selection("anthropic", "claude-sonnet-4-20250514")))

    resolved = resolve_llm_settings()

    assert resolved is not None
    assert resolved.primary.provider == "anthropic"
    assert resolved.primary.api_key_present is True
    assert resolved.primary.ready is True


def test_resolve_llm_settings_keeps_local_ready_without_api_key(tmp_path, monkeypatch):
    """Local OpenAI-compatible models should be ready without an API key."""
    _clear_runtime_llm_overrides(monkeypatch)
    config_path = tmp_path / "local.toml"
    monkeypatch.setattr("musegent.config.config.llm_config_path_override", config_path)
    monkeypatch.setattr("musegent.config.config.local_llm_base_url", "http://127.0.0.1:11434/v1")

    store = LLMSettingsStore()
    store.save(
        LLMSettings(
            primary=build_selection("local", "qwen2.5:14b-instruct", "http://127.0.0.1:11434/v1")
        )
    )

    resolved = resolve_llm_settings()

    assert resolved is not None
    assert resolved.primary.provider == "local"
    assert resolved.primary.api_key_present is False
    assert resolved.primary.ready is True


def test_cli_connect_saves_primary_and_fallback(tmp_path, monkeypatch):
    """`musegent connect` should save non-interactive provider selections."""
    _clear_runtime_llm_overrides(monkeypatch)
    config_path = tmp_path / "cli-config.toml"
    monkeypatch.setattr("musegent.config.config.llm_config_path_override", config_path)

    result = runner.invoke(
        app,
        [
            "connect",
            "--provider",
            "anthropic",
            "--model",
            "claude-sonnet-4-20250514",
            "--fallback-provider",
            "local",
            "--fallback-model",
            "qwen2.5:14b",
            "--fallback-base-url",
            "http://127.0.0.1:11434/v1",
        ],
    )

    assert result.exit_code == 0
    assert "LLM connection saved." in result.stdout

    saved = LLMSettingsStore().load()
    assert saved is not None
    assert saved.primary.provider == "anthropic"
    assert saved.fallback is not None
    assert saved.fallback.provider == "local"


def test_cli_config_json_reports_active_settings(tmp_path, monkeypatch):
    """`musegent config --json` should report the active saved configuration."""
    _clear_runtime_llm_overrides(monkeypatch)
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr("musegent.config.config.llm_config_path_override", config_path)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    store = LLMSettingsStore()
    store.save(LLMSettings(primary=build_selection("openai", "gpt-4.1-mini")))

    result = runner.invoke(app, ["config", "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["primary"]["provider"] == "openai"
    assert payload["primary"]["api_key_present"] is True
