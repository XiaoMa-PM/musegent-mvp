"""Intent Classifier for MuseGent Gateway layer.

Per PROJECT_RULES §4.1 and §4.3, intent classification belongs to the
Gateway layer — it runs after message normalization, before business
logic dispatch to Core.
"""

from __future__ import annotations

from musegent.gateway.intake.intents import IntentType


class IntentClassifier:
    """Classifies inbound messages into MuseGent intent types.

    This classifier is intentionally simple for MVP. It pattern-matches
    on command prefixes and defaults everything else to capture_record.

    V2 will use LLM-based classification for nuanced intent detection.
    """

    # Command prefixes that map to specific intents
    COMMAND_PREFIXES: dict[str, IntentType] = {
        "/add": IntentType.CAPTURE_RECORD,
        "/recall": IntentType.RECALL_QUERY,
        "/search": IntentType.SEARCH_EXISTING,
        "/list": IntentType.LIST_RECORDS,
        "/stats": IntentType.STATS,
        "/help": IntentType.HELP,
    }

    def classify(self, text: str) -> IntentType:
        """Classify a message into an intent type.

        Args:
            text: The message content to classify.

        Returns:
            The classified IntentType.

        MVP Logic:
            - Commands starting with known prefixes (/add, /recall, etc.)
              map to their respective intents
            - Bare text (no leading slash) → capture_record
            - Unknown slash commands → unsupported_command
        """
        text = text.strip()

        if not text:
            return IntentType.UNSUPPORTED_COMMAND

        # Check if it starts with a known command prefix
        if text.startswith("/"):
            # Find the longest matching prefix
            for prefix, intent in self.COMMAND_PREFIXES.items():
                if text.startswith(prefix):
                    return intent
            # Unknown slash command
            return IntentType.UNSUPPORTED_COMMAND

        # Default: plain text is a capture intent
        return IntentType.CAPTURE_RECORD

    def is_capture(self, text: str) -> bool:
        """Check if the message is a capture_record intent.

        Args:
            text: The message content to check.

        Returns:
            True if the message should be captured.
        """
        return self.classify(text) == IntentType.CAPTURE_RECORD

    def is_recall(self, text: str) -> bool:
        """Check if the message is a recall_query intent.

        Args:
            text: The message content to check.

        Returns:
            True if the message is a recall query.
        """
        return self.classify(text) == IntentType.RECALL_QUERY

    def is_search(self, text: str) -> bool:
        """Check if the message is a search_existing intent.

        Args:
            text: The message content to check.

        Returns:
            True if the message is a search query.
        """
        return self.classify(text) == IntentType.SEARCH_EXISTING

    def is_unsupported(self, text: str) -> bool:
        """Check if the message is an unsupported_command intent.

        Args:
            text: The message content to check.

        Returns:
            True if the message is unsupported.
        """
        return self.classify(text) == IntentType.UNSUPPORTED_COMMAND
