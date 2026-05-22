"""Core data structures for MuseGent cognitive processing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CaptureResult:
    """Structured result from MuseGent's 5-step AI capture pipeline.

    This is the core output of Phase 3 — a pure data container that
    carries the 5 required fields from the AI pipeline into storage.
    """

    summary: str
    """Minimal summary of the captured content (≤50 chars)."""

    why_saved: str
    """Inferred intent: why the user chose to save this item."""

    context: str
    """Hypothesized working context at time of capture."""

    topics: list[str] = field(default_factory=list)
    """Related topics useful for future recall."""

    actions: list[str] = field(default_factory=list)
    """Suggested next actions (1–3 concrete, low-overhead)."""

    confidence: float = 0.0
    """Lowest confidence across all 5 pipeline steps [0.0–1.0]."""

    def to_record_fields(self) -> dict[str, Any]:
        """Return fields ready to be stored in a Record.

        Returns:
            Dictionary matching Record field names.
        """
        return {
            "summary": self.summary,
            "why_saved": self.why_saved,
            "context": self.context,
            "topics": self.topics,
            "actions": self.actions,
            "confidence": self.confidence,
        }
