"""Guardrails for MuseGent Gateway layer.

Provides security protections: rate limiting, deduplication,
allowlist/denylist, and permission checks.

Per PROJECT_RULES §4.1, guardrails are part of the Gateway layer
and do NOT contain business logic.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from musegent.gateway.normalizer import InboundMessage


@dataclass
class GuardrailsResult:
    """Result of a guardrails check.

    Attributes:
        allowed: Whether the message passed all checks.
        reason: Human-readable reason if blocked.
        dedup_key: The deduplication key used (for logging).
    """

    allowed: bool
    reason: str | None = None
    dedup_key: str | None = None


class Guardrails:
    """Security checks for inbound messages.

    Checks performed (in order):
      1. Permission: platform/channel is allowlisted
      2. Rate limit: too many messages in time window
      3. Deduplication: duplicate within window

    For MVP, permission is based on platform + chat_type.
    V2 will add per-user allowlists for Weixin groups.
    """

    def __init__(
        self,
        dedup_window: int = 300,
        rate_limit_per_window: int = 20,
        rate_limit_window: int = 60,
    ) -> None:
        """Initialize guardrails.

        Args:
            dedup_window: Deduplication window in seconds (default 5 min).
            rate_limit_per_window: Max messages per user per window.
            rate_limit_window: Rate limit window in seconds.
        """
        self._dedup_window = dedup_window
        self._rate_limit_per_window = rate_limit_per_window
        self._rate_limit_window = rate_limit_window
        # In-memory deduplication cache: dedup_key -> (timestamp, message_id)
        self._dedup_cache: dict[str, tuple[float, str]] = {}
        self._rl_cache: dict[str, int] = {}  # rate limit: key -> count

    def check(self, message: InboundMessage) -> GuardrailsResult:
        """Run all guardrails checks on an inbound message.

        Args:
            message: The normalized inbound message.

        Returns:
            GuardrailsResult indicating if the message is allowed.
        """
        # 1. Permission check
        perm = self._check_permission(message)
        if not perm.allowed:
            return perm

        # 2. Rate limit check
        rate = self._check_rate_limit(message)
        if not rate.allowed:
            return rate

        # 3. Deduplication check
        dedup = self._check_dedup(message)
        if not dedup.allowed:
            return dedup

        return GuardrailsResult(allowed=True, dedup_key=dedup.dedup_key)

    def _check_permission(self, message: InboundMessage) -> GuardrailsResult:
        """Check if the platform/channel combination is allowed.

        Rules (per PROJECT_RULES §7.3):
          - Feishu group: default @mention required (enforced in intake)
          - Feishu DM: always allowed
          - Weixin group: default disabled (allowlist in V2)
          - Weixin DM: always allowed
          - CLI: always allowed
        """
        platform = message.platform

        if platform == "feishu":
            # Feishu DM and group both allowed; group requires @mention
            return GuardrailsResult(allowed=True)

        elif platform == "weixin":
            # Weixin DM allowed; group requires allowlist (V2)
            if "group" in message.session_key:
                return GuardrailsResult(
                    allowed=False,
                    reason="Weixin group chat is not yet supported.",
                )
            return GuardrailsResult(allowed=True)

        elif platform == "cli":
            return GuardrailsResult(allowed=True)

        return GuardrailsResult(
            allowed=False,
            reason=f"Unsupported platform: {platform}",
        )

    def _check_rate_limit(self, message: InboundMessage) -> GuardrailsResult:
        """Check if the user is within rate limits.

        Per-user rate limiting within a session.
        """
        now = time.time()
        key = f"rl:{message.session_key}"

        # Clean old entries (expired = last touch > window ago)
        # Store as (timestamp, count)
        self._rl_cache = {
            k: v for k, v in self._rl_cache.items()
            if now - v[0] < self._rate_limit_window
        }

        entry = self._rl_cache.get(key, (now, 0))
        count = entry[1]
        if count >= self._rate_limit_per_window:
            return GuardrailsResult(
                allowed=False,
                reason=f"Rate limit exceeded. Try again in a moment.",
            )
        self._rl_cache[key] = (now, count + 1)
        return GuardrailsResult(allowed=True)

    def _check_dedup(self, message: InboundMessage) -> GuardrailsResult:
        """Check for duplicate messages within the deduplication window.

        Uses message_id (platform-native) for dedup — this correctly handles
        Feishu's at-least-once redelivery of the same event. Content-based
        dedup is NOT used because it would block intentional repeated captures
        (e.g. user sends "hello" twice) and conflict with Feishu retries.

        Commands (content starting with /) are never deduped — they are
        intentional repeatable actions.
        """
        now = time.time()

        # Commands are never deduped — intentional, repeatable actions
        if message.content.startswith("/"):
            return GuardrailsResult(allowed=True)

        # Clean expired entries (by message_id → timestamp)
        expired = [k for k, v in self._dedup_cache.items() if now - v > 300]
        for k in expired:
            del self._dedup_cache[k]

        # Dedup by platform-native message_id
        msg_id = message.message_id
        if msg_id and msg_id in self._dedup_cache:
            ts = self._dedup_cache[msg_id]
            if now - ts < self._dedup_window:
                return GuardrailsResult(
                    allowed=False,
                    reason=f"Duplicate message (already processed).",
                    dedup_key=msg_id,
                )

        # Store with timestamp
        if msg_id:
            self._dedup_cache[msg_id] = now
        return GuardrailsResult(allowed=True, dedup_key=msg_id)

    def is_group_mention_required(self, message: InboundMessage) -> bool:
        """Check if a group message requires @mention.

        For Feishu groups, @mention is required by default.
        This should be called after guardrails check.

        Args:
            message: The normalized inbound message.

        Returns:
            True if this is a group message without @mention.
        """
        if message.platform == "feishu" and "group" in message.session_key:
            return not message.mention
        return False
