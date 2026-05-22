"""Feishu WebSocket client for MuseGent Gateway layer.

Uses lark-oapi WebSocket long connection (长连接) mode — no ngrok or
public URL required. Feishu pushes events over this persistent connection.

Per PROJECT_RULES §4.1, adapters connect to platforms, receive raw events,
parse fields, and hand off to normalizer. They do NOT contain business logic.

Usage:
    python -c "
    from musegent.gateway.adapters.feishu_ws_client import run_feishu_bot
    run_feishu_bot()  # Starts the WebSocket client, runs forever
    "
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from lark_oapi.event.dispatcher_handler import EventDispatcherHandler
from lark_oapi.ws.client import Client as FeishuWSClient
from lark_oapi.core.enum import LogLevel

from musegent.config import config
from musegent.gateway.delivery import Delivery
from musegent.gateway.intake.pipeline import IntakePipeline
from musegent.gateway.normalizer import MessageNormalizer
from musegent.storage.record_store import RecordStore

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Event data model
# ---------------------------------------------------------------------------


class P2ImMessageReceiveV1Data:
    """Parsed message event data from Feishu."""

    def __init__(self, d: dict | None = None):
        if d is None:
            d = {}
        self.message_id: str = d.get("message_id", "")
        self.chat_id: str = d.get("chat_id", "")
        self.chat_type: str = d.get("chat_type", "p2p")
        self.sender: dict = d.get("sender", {})
        self.content: str = d.get("content", "")
        self.create_time: str = d.get("create_time", "")

    @property
    def sender_id(self) -> str:
        return self.sender.get("sender_id", {}).get("open_id", "")


def _build_event_handler(pipeline: IntakePipeline, delivery_service):
    """Build a Feishu event handler that processes messages through the intake pipeline."""

    def on_message_receive(event: Any) -> None:
        """Handle incoming message events from Feishu WebSocket."""
        try:
            event_data = event.event  # P2ImMessageReceiveV1Data object

            # P2ImMessageReceiveV1Data has .message (EventMessage) and .sender (EventSender)
            # NOT direct attributes on the data object itself
            msg_obj = getattr(event_data, "message", None)
            sender_obj = getattr(event_data, "sender", None)

            # Extract from EventMessage object
            msg_id = getattr(msg_obj, "message_id", "") or "" if msg_obj else ""
            chat_id = getattr(msg_obj, "chat_id", "") or "" if msg_obj else ""
            chat_type = getattr(msg_obj, "chat_type", "p2p") or "p2p"
            raw_content = getattr(msg_obj, "content", "{}") or "{}" if msg_obj else "{}"
            create_time = str(getattr(msg_obj, "create_time", "") or "") if msg_obj else ""
            mentions = getattr(msg_obj, "mentions", []) or [] if msg_obj else []

            # Extract sender open_id from EventSender → UserId chain
            sender_open_id = ""
            if sender_obj is not None:
                sender_id_obj = getattr(sender_obj, "sender_id", None)
                if sender_id_obj is not None:
                    sender_open_id = getattr(sender_id_obj, "open_id", "") or ""

            # Parse content (Feishu wraps text in JSON string)
            try:
                import json
                content_obj = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
                text = content_obj.get("text", "").strip() if isinstance(content_obj, dict) else str(raw_content)
            except Exception:
                text = raw_content if isinstance(raw_content, str) else str(raw_content)

            # Build payload for normalizer
            payload = {
                "message_id": msg_id,
                "chat_id": chat_id,
                "chat_type": chat_type,
                "sender": {
                    "sender_id": {"open_id": sender_open_id},
                },
                "content": raw_content,
                "create_time": create_time,
                "mentions": mentions,
            }

            # Normalize
            normalizer = MessageNormalizer()
            message = normalizer.normalize_feishu(payload)
            message.content = text  # Override with parsed text

            logger.info(f"[FEISHU_WS] Received: {text[:50]}")

            # Process async in a background thread (lark-oapi runs in its own event loop)
            def _run_async():
                import asyncio
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    result = loop.run_until_complete(pipeline.process(message))
                finally:
                    loop.close()

                if result.should_deliver and result.reply_text:
                    def _deliver():
                        loop2 = asyncio.new_event_loop()
                        asyncio.set_event_loop(loop2)
                        try:
                            ok = loop2.run_until_complete(
                                delivery_service.deliver(
                                    session_key=message.session_key,
                                    text=result.reply_text,
                                    metadata={"reply_message_id": message.raw.get("message_id")},
                                )
                            )
                            if not ok:
                                logger.error(f"[FEISHU_WS] Failed to deliver reply to {message.session_key}")
                        finally:
                            loop2.close()
                    thread = threading.Thread(target=_deliver)
                    thread.start()

            thread = threading.Thread(target=_run_async)
            thread.start()

        except Exception as exc:
            logger.exception(f"[FEISHU_WS] Error processing message: {exc}")

    return on_message_receive


def run_feishu_bot(
    app_id: str | None = None,
    app_secret: str | None = None,
) -> None:
    """Run the Feishu WebSocket bot (blocking — runs forever).

    Args:
        app_id: Feishu app ID (falls back to config).
        app_secret: Feishu app secret (falls back to config).
    """
    app_id = app_id or config.feishu_app_id
    app_secret = app_secret or config.feishu_app_secret

    if not app_id or not app_secret:
        raise RuntimeError(
            "Feishu credentials not configured. "
            "Set FEISHU_APP_ID and FEISHU_APP_SECRET in .env."
        )

    # Build dependencies
    store = RecordStore()
    pipeline = IntakePipeline(store=store)

    # Build event dispatcher handler
    delivery = Delivery()
    delivery_service = delivery.get_service("feishu")
    handler = (
        EventDispatcherHandler.builder(
            encrypt_key="",  # Not needed for WebSocket mode
            verification_token="",
        )
        .register_p2_im_message_receive_v1(_build_event_handler(pipeline, delivery_service))
        .build()
    )

    # Create WebSocket client
    client = FeishuWSClient(
        app_id=app_id,
        app_secret=app_secret,
        event_handler=handler,
        log_level=LogLevel.INFO,
        auto_reconnect=True,
    )

    logger.info("[FEISHU_WS] Starting Feishu WebSocket bot (long connection mode)...")
    logger.info("[FEISHU_WS] No ngrok or public URL needed — Feishu pushes events to us.")
    client.start()
