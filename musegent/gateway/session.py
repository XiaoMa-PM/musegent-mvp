"""Session Manager for MuseGent Gateway layer.

Per PROJECT_RULES §4.4, session_key rules:
  DM: platform:dm:{chat_id}:{user_id}
  Group: platform:group:{chat_id}:{user_id}

The session manager maintains lightweight in-memory state per session.
For MVP, no persistent session storage is needed.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionContext:
    """Lightweight context associated with a single session.

    Attributes:
        session_key: Unified session identifier.
        user_id: User ID within the session.
        last_message_at: Unix timestamp of last message.
        message_count: Number of messages in this session window.
        metadata: Arbitrary session-level data (e.g., pending record IDs).
    """

    session_key: str
    user_id: str
    last_message_at: float = field(default_factory=time.time)
    message_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def touch(self) -> None:
        """Update last activity timestamp and increment counter."""
        self.last_message_at = time.time()
        self.message_count += 1


class SessionManager:
    """Manages session state and context windows.

    For MVP, sessions are in-memory only. Each session tracks:
      - Last activity timestamp (for rate limiting)
      - Message count in the current window (for rate limiting)

    Session metadata can store pending record IDs or other
    ephemeral data needed for multi-step interactions.
    """

    def __init__(self, window_seconds: int = 60) -> None:
        """Initialize the session manager.

        Args:
            window_seconds: Time window for rate limiting (default 60s).
        """
        self._sessions: dict[str, SessionContext] = {}
        self._window_seconds = window_seconds

    def get_or_create(self, session_key: str, user_id: str) -> SessionContext:
        """Get or create a session context.

        Args:
            session_key: Unified session identifier.
            user_id: User ID within the session.

        Returns:
            The SessionContext for this session.
        """
        if session_key not in self._sessions:
            self._sessions[session_key] = SessionContext(
                session_key=session_key,
                user_id=user_id,
            )
        return self._sessions[session_key]

    def touch(self, session_key: str, user_id: str) -> SessionContext:
        """Mark a session as active and return its context.

        Args:
            session_key: Unified session identifier.
            user_id: User ID within the session.

        Returns:
            The updated SessionContext.
        """
        ctx = self.get_or_create(session_key, user_id)
        ctx.touch()
        return ctx

    def is_rate_limited(self, session_key: str, user_id: str, max_per_window: int = 20) -> bool:
        """Check if a session is within the rate limit.

        Args:
            session_key: Unified session identifier.
            user_id: User ID within the session.
            max_per_window: Maximum messages allowed per window.

        Returns:
            True if rate limited, False otherwise.
        """
        ctx = self.get_or_create(session_key, user_id)
        now = time.time()
        # Reset window if expired
        if now - ctx.last_message_at > self._window_seconds:
            ctx.message_count = 0
            ctx.last_message_at = now
        return ctx.message_count >= max_per_window

    def set_metadata(self, session_key: str, user_id: str, key: str, value: Any) -> None:
        """Store ephemeral metadata on a session.

        Args:
            session_key: Unified session identifier.
            user_id: User ID within the session.
            key: Metadata key.
            value: Metadata value.
        """
        ctx = self.get_or_create(session_key, user_id)
        ctx.metadata[key] = value

    def get_metadata(self, session_key: str, user_id: str, key: str, default: Any = None) -> Any:
        """Retrieve ephemeral metadata from a session.

        Args:
            session_key: Unified session identifier.
            user_id: User ID within the session.
            key: Metadata key.
            default: Default value if not found.

        Returns:
            The stored value or default.
        """
        ctx = self._sessions.get(session_key)
        if ctx is None:
            return default
        return ctx.metadata.get(key, default)

    @staticmethod
    def build_session_key(platform: str, chat_id: str, user_id: str, chat_type: str = "p2p") -> str:
        """Build a session key per PROJECT_RULES §4.4.

        Args:
            platform: feishu / weixin / cli.
            chat_id: Platform-native chat ID.
            user_id: Platform-native user ID.
            chat_type: "p2p" for DM, "group" for group chat.

        Returns:
            Canonical session key string.
        """
        if chat_type == "p2p":
            return f"{platform}:dm:{chat_id}:{user_id}"
        else:
            return f"{platform}:group:{chat_id}:{user_id}"
