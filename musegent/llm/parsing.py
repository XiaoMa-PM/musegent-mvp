"""Shared response parsing helpers for MuseGent provider clients."""

from __future__ import annotations

import json
import re
from typing import Any

from musegent.llm.exceptions import ErrorType, LLMError

_THINK_BLOCK_PATTERN = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def parse_json_response_text(text: str) -> dict[str, Any]:
    """Extract a JSON object from a model response string."""
    cleaned = _THINK_BLOCK_PATTERN.sub("", text).strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json\n", "", 1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match is None:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"Could not find JSON object in response: {cleaned[:200]}",
                retryable=True,
            )
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise LLMError(
                ErrorType.STRUCTURED_OUTPUT,
                f"Invalid JSON response: {cleaned[:200]}",
                retryable=True,
            ) from exc
