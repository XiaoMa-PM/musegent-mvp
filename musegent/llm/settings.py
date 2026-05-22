"""Persisted LLM connection settings for MuseGent."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from musegent.config import Config, config
from musegent.llm.registry import ProviderSpec, provider_registry

_SECTION_PATTERN = re.compile(r"^\[(?P<section>[A-Za-z0-9_.-]+)\]$")
_KEY_VALUE_PATTERN = re.compile(r'^(?P<key>[A-Za-z0-9_-]+)\s*=\s*"(?P<value>.*)"$')


@dataclass(frozen=True)
class ModelSelection:
    """A stored provider/model choice."""

    provider: str
    model: str
    base_url: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        """Serialize as a plain dictionary."""
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
        }


@dataclass(frozen=True)
class LLMSettings:
    """Primary and fallback LLM connection settings."""

    primary: ModelSelection
    fallback: ModelSelection | None = None

    def to_dict(self) -> dict[str, dict[str, str | None] | None]:
        """Serialize as a plain dictionary."""
        return {
            "primary": self.primary.to_dict(),
            "fallback": None if self.fallback is None else self.fallback.to_dict(),
        }


@dataclass(frozen=True)
class ResolvedModelSelection:
    """A model selection enriched with provider metadata and readiness."""

    provider: str
    provider_title: str
    model: str
    base_url: str | None
    api_key_env: str | None
    api_key_present: bool
    ready: bool

    def to_dict(self) -> dict[str, str | bool | None]:
        """Serialize as a plain dictionary."""
        return {
            "provider": self.provider,
            "provider_title": self.provider_title,
            "model": self.model,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "api_key_present": self.api_key_present,
            "ready": self.ready,
        }


@dataclass(frozen=True)
class ResolvedLLMSettings:
    """LLM settings together with their source path."""

    path: Path
    primary: ResolvedModelSelection
    fallback: ResolvedModelSelection | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize as a plain dictionary."""
        return {
            "path": str(self.path),
            "primary": self.primary.to_dict(),
            "fallback": None if self.fallback is None else self.fallback.to_dict(),
        }


class LLMSettingsStore:
    """Load and save LLM settings in a small TOML-like config file."""

    def __init__(self, runtime_config: Config = config) -> None:
        self.runtime_config = runtime_config

    @property
    def path(self) -> Path:
        """Resolve the config file path."""
        if self.runtime_config.llm_config_path is not None:
            return self.runtime_config.llm_config_path
        if self.runtime_config.llm_config_dir is not None:
            return self.runtime_config.llm_config_dir / "config.toml"
        return self.runtime_config.default_llm_config_path

    def exists(self) -> bool:
        """Return whether a persisted config file exists."""
        return self.path.exists()

    def load(self) -> LLMSettings | None:
        """Load settings from disk if present."""
        if not self.exists():
            return None

        text = self.path.read_text(encoding="utf-8")
        data = _parse_toml_subset(text)

        primary_data = data.get("llm.primary")
        if primary_data is None:
            return None

        primary = _selection_from_mapping(primary_data)
        fallback_data = data.get("llm.fallback")
        fallback = None if fallback_data is None else _selection_from_mapping(fallback_data)
        return LLMSettings(primary=primary, fallback=fallback)

    def save(self, settings: LLMSettings) -> Path:
        """Persist settings to disk and return the saved path."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(_dump_toml_subset(settings), encoding="utf-8")
        return self.path


def build_selection(provider: str, model: str, base_url: str | None = None) -> ModelSelection:
    """Validate and normalize a provider/model selection."""
    normalized_provider = provider.strip().lower()
    spec = provider_registry.get(normalized_provider)
    normalized_model = model.strip()

    if not normalized_model:
        raise ValueError("Model name cannot be empty.")

    normalized_base_url = None if base_url is None or not base_url.strip() else base_url.strip()
    if spec.requires_base_url and not normalized_base_url:
        raise ValueError(f"Provider `{normalized_provider}` requires a base URL.")

    return ModelSelection(
        provider=normalized_provider,
        model=normalized_model,
        base_url=normalized_base_url,
    )


def resolve_llm_settings(runtime_config: Config = config) -> ResolvedLLMSettings | None:
    """Resolve active LLM settings from env overrides and saved config."""
    store = LLMSettingsStore(runtime_config)
    persisted = store.load()

    primary = _resolve_selection(
        persisted.primary if persisted is not None else None,
        provider_override=runtime_config.llm_provider,
        model_override=runtime_config.llm_model,
        runtime_config=runtime_config,
    )
    if primary is None:
        return None

    fallback = _resolve_selection(
        persisted.fallback if persisted is not None else None,
        provider_override=runtime_config.llm_fallback_provider,
        model_override=runtime_config.llm_fallback_model,
        runtime_config=runtime_config,
    )

    return ResolvedLLMSettings(
        path=store.path,
        primary=primary,
        fallback=fallback,
    )


def _resolve_selection(
    persisted: ModelSelection | None,
    *,
    provider_override: str | None,
    model_override: str | None,
    runtime_config: Config,
) -> ResolvedModelSelection | None:
    provider = provider_override or (persisted.provider if persisted is not None else None)
    model = model_override or (persisted.model if persisted is not None else None)
    if not provider or not model:
        return None

    spec = provider_registry.get(provider.strip().lower())
    base_url = _resolve_base_url(spec, persisted, runtime_config)
    api_key_present = _api_key_present(spec, runtime_config)
    ready = (not spec.requires_api_key or api_key_present) and (
        not spec.requires_base_url or bool(base_url)
    )

    return ResolvedModelSelection(
        provider=spec.key,
        provider_title=spec.title,
        model=model.strip(),
        base_url=base_url,
        api_key_env=spec.api_key_env,
        api_key_present=api_key_present,
        ready=ready,
    )


def _resolve_base_url(
    spec: ProviderSpec,
    persisted: ModelSelection | None,
    runtime_config: Config,
) -> str | None:
    if spec.key == "local":
        return runtime_config.local_llm_base_url or (
            persisted.base_url if persisted is not None else None
        ) or spec.default_base_url
    return (
        runtime_config.llm_base_url
        or (persisted.base_url if persisted is not None else None)
        or spec.default_base_url
    )


def _api_key_present(spec: ProviderSpec, runtime_config: Config) -> bool:
    if spec.api_key_env is None:
        return False
    return bool(os.getenv(spec.api_key_env) or _config_api_key_value(spec.key, runtime_config))


def _config_api_key_value(provider: str, runtime_config: Config) -> str | None:
    mapping = {
        "anthropic": runtime_config.anthropic_api_key,
        "openai": runtime_config.openai_api_key,
        "qwen": runtime_config.qwen_api_key,
        "minimax": runtime_config.minimax_api_key,
        "glm": runtime_config.glm_api_key,
        "local": runtime_config.local_llm_api_key,
    }
    return mapping.get(provider)


def _selection_from_mapping(values: dict[str, str]) -> ModelSelection:
    return build_selection(
        provider=values["provider"],
        model=values["model"],
        base_url=values.get("base_url"),
    )


def _parse_toml_subset(text: str) -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = {}
    section: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        section_match = _SECTION_PATTERN.match(line)
        if section_match:
            section = section_match.group("section")
            data.setdefault(section, {})
            continue

        key_match = _KEY_VALUE_PATTERN.match(line)
        if key_match and section is not None:
            data[section][key_match.group("key")] = _unescape_toml_string(
                key_match.group("value")
            )
            continue

        raise ValueError(f"Unsupported config line: {raw_line}")

    return data


def _dump_toml_subset(settings: LLMSettings) -> str:
    lines = [
        "# MuseGent LLM connection settings",
        "# Generated by `musegent connect`.",
        "",
        "[llm.primary]",
        f'provider = "{_escape_toml_string(settings.primary.provider)}"',
        f'model = "{_escape_toml_string(settings.primary.model)}"',
    ]
    if settings.primary.base_url:
        lines.append(f'base_url = "{_escape_toml_string(settings.primary.base_url)}"')

    if settings.fallback is not None:
        lines.extend(
            [
                "",
                "[llm.fallback]",
                f'provider = "{_escape_toml_string(settings.fallback.provider)}"',
                f'model = "{_escape_toml_string(settings.fallback.model)}"',
            ]
        )
        if settings.fallback.base_url:
            lines.append(f'base_url = "{_escape_toml_string(settings.fallback.base_url)}"')

    lines.append("")
    return "\n".join(lines)


def _escape_toml_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _unescape_toml_string(value: str) -> str:
    return value.replace('\\"', '"').replace("\\\\", "\\")
