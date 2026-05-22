"""Basic provider health checks for MuseGent's configured models."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from musegent.config import Config, config
from musegent.llm.exceptions import classify_exception
from musegent.llm.factory import build_client
from musegent.llm.retry_handler import RetryHandler
from musegent.llm.settings import ResolvedLLMSettings, ResolvedModelSelection, resolve_llm_settings


@dataclass(frozen=True)
class HealthcheckResult:
    """Single model healthcheck result."""

    role: str
    provider: str
    model: str
    ready: bool
    ok: bool
    latency_ms: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize to a JSON-friendly mapping."""
        return {
            "role": self.role,
            "provider": self.provider,
            "model": self.model,
            "ready": self.ready,
            "ok": self.ok,
            "latency_ms": self.latency_ms,
            "error": self.error,
        }


@dataclass(frozen=True)
class HealthcheckReport:
    """Healthcheck report for all configured models."""

    config_path: str
    checks: list[HealthcheckResult]

    @property
    def ok(self) -> bool:
        """Return whether every configured check passed."""
        return all(check.ok for check in self.checks)

    def to_dict(self) -> dict[str, object]:
        """Serialize to a JSON-friendly mapping."""
        return {
            "config_path": self.config_path,
            "ok": self.ok,
            "checks": [check.to_dict() for check in self.checks],
        }


class LLMHealthcheck:
    """Run lightweight connectivity checks against configured models."""

    def __init__(
        self,
        settings: ResolvedLLMSettings,
        *,
        runtime_config: Config = config,
        retry_handler: RetryHandler | None = None,
    ) -> None:
        self.settings = settings
        self.runtime_config = runtime_config
        self.retry_handler = retry_handler or RetryHandler(max_retries=0)

    @classmethod
    def from_config(cls, runtime_config: Config = config) -> "LLMHealthcheck":
        """Build a healthcheck from current config."""
        settings = resolve_llm_settings(runtime_config)
        if settings is None:
            raise ValueError("LLM is not configured. Run `musegent connect` first.")
        return cls(settings, runtime_config=runtime_config)

    def run(self) -> HealthcheckReport:
        """Run checks for primary and fallback models."""
        checks = [self._probe("primary", self.settings.primary)]
        if self.settings.fallback is not None:
            checks.append(self._probe("fallback", self.settings.fallback))
        return HealthcheckReport(config_path=str(self.settings.path), checks=checks)

    def _probe(self, role: str, selection: ResolvedModelSelection) -> HealthcheckResult:
        if not selection.ready:
            return HealthcheckResult(
                role=role,
                provider=selection.provider,
                model=selection.model,
                ready=False,
                ok=False,
                error="Config is not ready. Check API key and base URL settings.",
            )

        try:
            client = build_client(selection, self.runtime_config)
        except Exception as exc:  # noqa: BLE001
            return HealthcheckResult(
                role=role,
                provider=selection.provider,
                model=selection.model,
                ready=selection.ready,
                ok=False,
                error=str(classify_exception(exc)),
            )

        start = perf_counter()
        try:
            result = self.retry_handler.execute(
                lambda: client.structured_output(
                    'Return JSON only: {"status":"ok"}',
                    {"status": ""},
                    timeout=self.runtime_config.llm_timeout,
                )
            )
        except Exception as exc:  # noqa: BLE001
            return HealthcheckResult(
                role=role,
                provider=selection.provider,
                model=selection.model,
                ready=selection.ready,
                ok=False,
                latency_ms=int((perf_counter() - start) * 1000),
                error=str(classify_exception(exc)),
            )

        status = str(result.get("status", "")).strip().lower()
        if status != "ok":
            return HealthcheckResult(
                role=role,
                provider=selection.provider,
                model=selection.model,
                ready=selection.ready,
                ok=False,
                latency_ms=int((perf_counter() - start) * 1000),
                error=f"Unexpected healthcheck payload: {result}",
            )

        return HealthcheckResult(
            role=role,
            provider=selection.provider,
            model=selection.model,
            ready=selection.ready,
            ok=True,
            latency_ms=int((perf_counter() - start) * 1000),
        )
