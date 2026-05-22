"""Message Normalizer for MuseGent Gateway layer.

Converts platform-specific message formats (Feishu, Weixin, etc.)
into the unified InboundMessage structure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal


@dataclass
class InboundMessage:
    """Unified inbound message structure across all platforms.

    All platform adapters must produce this structure after
    normalization. It is passed to session, guardrails, and intake.

    Attributes:
        message_id: Platform-native message ID.
        platform: Source platform (feishu / weixin / cli).
        session_key: Unified session identifier.
        user_id: Platform-native user ID.
        chat_id: Platform-native chat/channel ID.
        content: Normalized text content.
        link: Extracted URL or None.
        mention: Whether the bot was @mentioned (group channels).
        timestamp: When the message was sent.
        raw: Original platform payload for debugging.
    """

    message_id: str
    platform: Literal["feishu", "weixin", "wecom", "cli"]
    session_key: str
    user_id: str
    chat_id: str
    content: str
    link: str | None = None
    mention: bool = False
    timestamp: datetime = field(default_factory=datetime.now)
    raw: dict[str, Any] = field(default_factory=dict)


class MessageNormalizer:
    """Normalizes platform messages into InboundMessage.

    Each platform has its own adapter that calls the appropriate
    normalize_* method. The normalizer is shared across platforms.
    """

    def normalize_feishu(self, payload: dict[str, Any]) -> InboundMessage:
        """Convert a Feishu event payload to InboundMessage.

        Args:
            payload: Feishu event callback payload. Expected schema:
                {
                    "message_id": str,
                    "chat_id": str,
                    "sender": {"sender_id": {"open_id": str}},
                    "content": str,  # JSON string with "text" key
                    "create_time": str,
                    "mentions": [{"key": "@_user_1", "id": {...}}] or [],
                }

        Returns:
            Normalized InboundMessage.

        Raises:
            ValueError: If required fields are missing.
        """
        try:
            # Parse content field (Feishu wraps text in JSON string)
            raw_content = payload.get("content", "{}")
            content_obj = (
                json.loads(raw_content) if isinstance(raw_content, str) else raw_content
            )
            text = content_obj.get("text", "").strip()
        except Exception:
            text = payload.get("content", "")

        # Extract mentions
        mentions = payload.get("mentions", [])
        is_mentioned = bool(mentions)

        # Extract sender user_id
        sender = payload.get("sender", {})
        sender_id_obj = sender.get("sender_id", {})
        user_id = sender_id_obj.get("open_id", sender.get("sender_id", ""))

        # Session key: DM vs group
        # For DM: use user_id (sender's open_id) as both user and chat identifier
        # Feishu DM chat_id equals the sender's open_id
        chat_id = payload.get("chat_id", "")
        chat_type = payload.get("chat_type", "unknown")
        if chat_type == "p2p":
            # DM: chat_id is the other participant's open_id (same as user_id)
            # Use feishu:dm:{open_id} format, no extra colon
            session_key = f"feishu:dm:{user_id}"
        else:
            session_key = f"feishu:group:{chat_id}:{user_id}"

        # Parse timestamp (Feishu returns milliseconds since epoch, 13 digits)
        create_time = payload.get("create_time", "")
        try:
            ts = int(create_time)
            # If it looks like milliseconds (13+ digits), convert to seconds
            if ts > 1e12:
                ts = ts / 1000
            timestamp = datetime.fromtimestamp(ts)
        except (ValueError, TypeError, OSError):
            timestamp = datetime.now()

        return InboundMessage(
            message_id=payload.get("message_id", ""),
            platform="feishu",
            session_key=session_key,
            user_id=user_id,
            chat_id=chat_id,
            content=text,
            link=None,  # extracted in intake layer
            mention=is_mentioned,
            timestamp=timestamp,
            raw=payload,
        )

    def normalize_weixin(self, payload: dict[str, Any]) -> InboundMessage:
        """Convert a Weixin message payload to InboundMessage.

        Args:
            payload: Weixin message payload. Expected schema:
                {
                    "msg_id": str,
                    "wxid": str,  # from user
                    "to_wxid": str,  # to user/bot
                    "content": str,
                    "create_time": int,
                }

        Returns:
            Normalized InboundMessage.
        """
        import json

        try:
            raw_content = payload.get("content", "{}")
            content_obj = (
                json.loads(raw_content) if isinstance(raw_content, str) else raw_content
            )
            text = content_obj.get("text", content_obj.get("content", "")).strip()
        except Exception:
            text = payload.get("content", "")

        user_id = payload.get("wxid", "")
        chat_id = payload.get("to_wxid", "")
        # Weixin: p2p chat
        session_key = f"weixin:dm:{chat_id}:{user_id}"

        create_time = payload.get("create_time", 0)
        try:
            timestamp = datetime.fromtimestamp(int(create_time))
        except (ValueError, TypeError):
            timestamp = datetime.now()

        return InboundMessage(
            message_id=payload.get("msg_id", ""),
            platform="weixin",
            session_key=session_key,
            user_id=user_id,
            chat_id=chat_id,
            content=text,
            link=None,
            mention=False,  # Weixin doesn't have @mention mechanism in same way
            timestamp=timestamp,
            raw=payload,
        )

    def normalize(self, platform: str, payload: dict[str, Any]) -> InboundMessage:
        """Normalize a payload from any supported platform.

        Args:
            platform: Platform name (feishu / weixin / wecom / cli).
            payload: Raw platform payload.

        Returns:
            Normalized InboundMessage.
        """
        if platform == "feishu":
            return self.normalize_feishu(payload)
        elif platform == "weixin":
            return self.normalize_weixin(payload)
        elif platform == "wecom":
            return self.normalize_wecom(payload)
        elif platform == "cli":
            return self.normalize_cli(payload)
        else:
            raise ValueError(f"Unsupported platform: {platform}")

    def normalize_wecom(self, payload: dict[str, Any]) -> InboundMessage:
        """Convert a WeCom message payload to InboundMessage.

        Args:
            payload: WeCom message payload. Expected schema:
                {
                    "msg_id": str,
                    "wxid": str,  # from user (sender userid)
                    "to_wxid": str,  # to user/bot (chatid)
                    "content": str,
                    "create_time": int,
                    "is_group": bool,
                    "reply_text": str | None,
                }

        Returns:
            Normalized InboundMessage.
        """
        import json

        try:
            raw_content = payload.get("content", "{}")
            content_obj = (
                json.loads(raw_content) if isinstance(raw_content, str) else raw_content
            )
            text = content_obj.get("text", content_obj.get("content", "")).strip()
        except Exception:
            text = payload.get("content", "")

        user_id = payload.get("wxid", "")
        chat_id = payload.get("to_wxid", "")
        is_group = payload.get("is_group", False)

        if is_group:
            session_key = f"wecom:group:{chat_id}:{user_id}"
        else:
            session_key = f"wecom:dm:{chat_id}:{user_id}"

        create_time = payload.get("create_time", 0)
        try:
            timestamp = datetime.fromtimestamp(int(create_time))
        except (ValueError, TypeError):
            timestamp = datetime.now()

        # Handle reply text
        reply_text = payload.get("reply_text")
        content = text
        if not content and reply_text:
            content = reply_text

        return InboundMessage(
            message_id=payload.get("msg_id", ""),
            platform="wecom",
            session_key=session_key,
            user_id=user_id,
            chat_id=chat_id,
            content=content,
            link=None,
            mention=False,
            timestamp=timestamp,
            raw=payload,
        )

    def normalize_cli(self, payload: dict[str, Any]) -> InboundMessage:
        """Normalize a CLI input to InboundMessage (for testing/debug).

        Args:
            payload: Dict with content, user_id, etc.

        Returns:
            Normalized InboundMessage.
        """
        return InboundMessage(
            message_id=payload.get("message_id", "cli-local"),
            platform="cli",
            session_key=payload.get("session_key", "cli:local"),
            user_id=payload.get("user_id", "cli-user"),
            chat_id=payload.get("chat_id", "cli"),
            content=payload.get("content", ""),
            link=payload.get("link"),
            mention=True,  # CLI always "mentioned"
            timestamp=datetime.now(),
            raw=payload,
        )


import json
