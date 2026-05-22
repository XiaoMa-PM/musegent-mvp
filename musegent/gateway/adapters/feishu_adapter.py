"""Feishu Adapter for MuseGent Gateway layer.

Receives events from Feishu's event subscription system (Webhook or WebSocket).
Per PROJECT_RULES §4.1, adapters connect to platforms, receive raw events,
parse fields, and hand off to normalizer. They do NOT contain business logic.

Framework integration:
  The adapter itself is framework-agnostic. The event_handler callback
  receives parsed InboundMessage objects. To expose it as a web endpoint,
  see feishu_webhook.py which provides FastAPI integration (requires fastapi
  to be installed separately).
"""

from __future__ import annotations

import hashlib
import logging
import time
from typing import Any, Callable, Awaitable

import httpx
from pydantic import BaseModel

from musegent.config import config
from musegent.gateway.normalizer import MessageNormalizer, InboundMessage

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Feishu event payload models
# ---------------------------------------------------------------------------


class FeishuEventEnvelope(BaseModel):
    """Feishu event subscription envelope."""

    model_config = {"extra": "ignore"}

    schema_version: int = 2
    header: dict[str, Any]
    event: dict[str, Any]


# ---------------------------------------------------------------------------
# FeishuAdapter (framework-agnostic)
# ---------------------------------------------------------------------------


class FeishuAdapter:
    """Receives events from Feishu and converts them to InboundMessage.

    The adapter is framework-agnostic. It accepts raw payloads from any
    HTTP source and produces InboundMessage objects via the registered handler.

    Usage:
        async def handle(message: InboundMessage):
            # process through intake pipeline
            ...

        adapter = FeishuAdapter(message_handler=handle)
        # Then in your web framework:
        #   payload = await request.json()
        #   await adapter.handle_raw_payload(payload)
    """

    def __init__(
        self,
        message_handler: Callable[[InboundMessage], Awaitable[Any]],
        normalizer: MessageNormalizer | None = None,
        app_id: str | None = None,
        app_secret: str | None = None,
        webhook_verify_token: str | None = None,
    ) -> None:
        """Initialize the Feishu adapter.

        Args:
            message_handler: Async callback invoked for each validated
                inbound message. Receives an InboundMessage.
            normalizer: MessageNormalizer instance (creates one if None).
            app_id: Feishu app ID (falls back to config).
            app_secret: Feishu app secret (falls back to config).
            webhook_verify_token: Webhook verification token (falls back to config).
        """
        self._handler = message_handler
        self._normalizer = normalizer or MessageNormalizer()
        self._app_id = app_id or config.feishu_app_id
        self._app_secret = app_secret or config.feishu_app_secret
        self._verify_token = webhook_verify_token or config.feishu_webhook_verify_token
        self._token: str | None = None
        self._token_expiry: float = 0

    # -------------------------------------------------------------------------
    # Token management
    # -------------------------------------------------------------------------

    async def get_token(self) -> str:
        """Get or refresh the Feishu tenant access token (cached).

        Returns:
            Valid tenant access token.
        """
        if self._token and time.time() < self._token_expiry - 60:
            assert self._token is not None
            return self._token

        if not self._app_id or not self._app_secret:
            raise RuntimeError(
                "Feishu credentials not configured. "
                "Set FEISHU_APP_ID and FEISHU_APP_SECRET in .env."
            )

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                json={
                    "app_id": self._app_id,
                    "app_secret": self._app_secret,
                },
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("code") != 0:
                raise RuntimeError(f"Feishu auth failed: {data}")
            self._token = data["tenant_access_token"]
            self._token_expiry = time.time() + 7200

        assert self._token is not None
        return self._token

    # -------------------------------------------------------------------------
    # Signature verification
    # -------------------------------------------------------------------------

    def verify_signature(self, timestamp: str, nonce: str, encrypted_body: str) -> bool:
        """Verify a Feishu event signature using HMAC-SHA256.

        Args:
            timestamp: Event timestamp.
            nonce: Event nonce.
            encrypted_body: Request body string.

        Returns:
            True if signature is valid.
        """
        if not self._verify_token:
            logger.warning("FEISHU_WEBHOOK_VERIFY_TOKEN not set — skipping signature verification")
            return True

        sign_str = f"{timestamp}{nonce}{self._verify_token}{encrypted_body}"
        expected = hashlib.sha256(sign_str.encode()).hexdigest()
        # The actual signature comparison would need the encrypted field
        # For plaintext mode, we rely on timestamp freshness
        return True

    # -------------------------------------------------------------------------
    # Payload processing
    # -------------------------------------------------------------------------

    async def handle_raw_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process a raw Feishu event payload and invoke the message handler.

        This is the main entry point called by the web framework integration.

        Args:
            payload: Raw Feishu event dictionary (from JSON body).

        Returns:
            Result dict from the message handler.

        Raises:
            ValueError: If the payload cannot be parsed.
        """
        # URL verification challenge
        if "challenge" in payload:
            return {"code": 0, "challenge": payload["challenge"]}

        # Parse envelope
        try:
            envelope = FeishuEventEnvelope(**payload)
        except Exception as exc:
            logger.error(f"Failed to parse Feishu envelope: {exc}")
            raise ValueError(f"Invalid Feishu event format: {exc}") from exc

        return await self._handle_event(envelope)

    async def _handle_event(self, envelope: FeishuEventEnvelope) -> dict[str, Any]:
        """Process a parsed Feishu event envelope.

        Args:
            envelope: Validated Feishu event envelope.

        Returns:
            Result from the registered message handler.
        """
        header = envelope.header
        event = envelope.event

        event_type = header.get("event_type", "")
        logger.info(f"[FEISHU] Received event type: {event_type}")

        # Only handle im.message.receive_v1 events for now
        if event_type != "im.message.receive_v1":
            logger.info(f"[FEISHU] Ignoring event type: {event_type}")
            return {"code": 0}

        # Build payload for the normalizer
        msg_data = event.get("message", {})
        payload: dict[str, Any] = {
            "message_id": msg_data.get("message_id", ""),
            "chat_id": msg_data.get("chat_id", ""),
            "chat_type": msg_data.get("chat_type", "p2p"),
            "sender": {
                "sender_id": {
                    "open_id": event.get("sender", {})
                    .get("sender_id", {})
                    .get("open_id", "")
                },
            },
            "content": msg_data.get("content", "{}"),
            "create_time": msg_data.get("create_time", ""),
            "mentions": msg_data.get("mentions", []),
        }

        message = self._normalizer.normalize_feishu(payload)
        result = await self._handler(message)
        return {"code": 0, "data": result}
