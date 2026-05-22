"""Task routing metadata for MuseGent's LLM layer."""

from __future__ import annotations

from enum import Enum


class TaskType(str, Enum):
    """Tasks currently implemented in MuseGent's capture pipeline."""

    CONTENT_UNDERSTANDING = "content_understanding"
    INTENT_GUESS = "intent_guess"
    CONTEXT_HYPOTHESIS = "context_hypothesis"
    RELATION_EXTRACTION = "relation_extraction"
    ACTION_SUGGESTION = "action_suggestion"
