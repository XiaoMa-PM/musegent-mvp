"""Prompt template exports."""

from musegent.llm.prompts.system import SYSTEM_PROMPT
from musegent.llm.prompts.tasks.action_suggestion import ACTION_SUGGESTION_PROMPT
from musegent.llm.prompts.tasks.content_understanding import (
    CONTENT_UNDERSTANDING_PROMPT,
)
from musegent.llm.prompts.tasks.context_hypothesis import CONTEXT_HYPOTHESIS_PROMPT
from musegent.llm.prompts.tasks.intent_guess import INTENT_GUESS_PROMPT
from musegent.llm.prompts.tasks.relation_extraction import RELATION_EXTRACTION_PROMPT

__all__ = [
    "ACTION_SUGGESTION_PROMPT",
    "CONTENT_UNDERSTANDING_PROMPT",
    "CONTEXT_HYPOTHESIS_PROMPT",
    "INTENT_GUESS_PROMPT",
    "RELATION_EXTRACTION_PROMPT",
    "SYSTEM_PROMPT",
]
