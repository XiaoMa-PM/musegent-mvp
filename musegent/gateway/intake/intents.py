"""Intent types for message classification in MuseGent Gateway layer."""

from __future__ import annotations

from enum import Enum


class IntentType(str, Enum):
    """Supported intent types for MuseGent message routing.

    MVP supports capture_record and unsupported_command.
    Other types are reserved for V2 features.
    """

    CAPTURE_RECORD = "capture_record"
    """User wants to capture a new record (default for plain text)."""

    RECALL_QUERY = "recall_query"
    """User wants to recall/resurface past records (V2)."""

    SEARCH_EXISTING = "search_existing"
    """User wants to search existing records (V2)."""

    APPEND_CONTEXT = "append_context"
    """User wants to append context to an existing record (V2)."""

    WEEKLY_DIGEST_TRIGGER = "weekly_digest_trigger"
    """Trigger for weekly digest summary (V2)."""

    LIST_RECORDS = "list_records"
    """User wants to list recent records."""

    STATS = "stats"
    """User wants to see capture statistics."""

    HELP = "help"
    """User wants to see the help message."""

    UNSUPPORTED_COMMAND = "unsupported_command"
    """Unrecognized command that cannot be handled."""
