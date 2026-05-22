"""Weixin Webhook server for MuseGent Gateway layer.

Provides a FastAPI HTTP endpoint for WeChat webhook callbacks.
If you have a public URL, WeChat can push events to this endpoint.
Otherwise, use weixin_adapter.py with long-polling (no public URL needed).

Per PROJECT_RULES §4.1, adapters connect to platforms, receive raw events,
parse fields, and hand off to normalizer. They do NOT contain business logic.

Usage:
    from musegent.gateway.adapters.weixin_webhook import create_weixin_router

    app.include_router(create_weixin_router(), prefix="/weixin", tags=["weixin"])
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import httpx

from musegent.config import config
from musegent.gateway.adapters.weixin_adapter import WeixinAdapter
from musegent.gateway.delivery import Delivery
from musegent.gateway.intake.pipeline import IntakePipeline
from musegent.gateway.normalizer import MessageNormalizer
from musegent.storage.record_store import RecordStore

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Weixin event handler (async processing in background thread)
# ---------------------------------------------------------------------------

def _build_event_handler(pipeline: IntakePipeline, delivery_service):
    """Build a Weixin event handler that processes messages through the intake pipeline."""

    def on_message(message) -> None:
        """Handle incoming message events from Weixin webhook."""
        try:
            logger.info(f"[WEIXIN_WEBHOOK] Received: {message.content[:50]}")

            # Process async in a background thread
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
                            # Weixin delivery via adapter's send_text
                            from musegent.gateway.adapters.weixin_adapter import WeixinAdapter
                            adapter = WeixinAdapter(
                                message_handler=lambda m: None,  # one-way, don't reply to reply
                                account_id=config.weixin_app_id,
                                token=config.weixin_app_secret,
                            )
                            # Extract context token from raw message for reply correlation
                            context_token = message.raw.get("context_token")
                            loop2.run_until_complete(
                                adapter.send_text(
                                    to_user_id=message.user_id,
                                    text=result.reply_text,
                                    context_token=context_token,
                                )
                            )
                        except Exception as exc:
                            logger.error(f"[WEIXIN_WEBHOOK] Failed to deliver reply: {exc}")
                        finally:
                            loop2.close()
                    thread = threading.Thread(target=_deliver)
                    thread.start()

            thread = threading.Thread(target=_run_async)
            thread.start()

        except Exception as exc:
            logger.exception(f"[WEIXIN_WEBHOOK] Error processing message: {exc}")

    return on_message


def create_weixin_router() -> Any:
    """Create a FastAPI router for Weixin webhook endpoints.

    Returns:
        FastAPI Router with POST /weixin/webhook endpoint.
    """
    try:
        from fastapi import APIRouter, Request, HTTPException, Query
        from pydantic import BaseModel
    except ImportError:
        raise RuntimeError(
            "FastAPI is required for Weixin webhook server. "
            "Install with: pip install fastapi uvicorn"
        )

    router = APIRouter()

    # Build shared pipeline and delivery service
    store = RecordStore()
    pipeline = IntakePipeline(store=store)
    delivery = Delivery()
    delivery_service = delivery.get_service("feishu")  # placeholder; Weixin uses adapter directly
    event_handler = _build_event_handler(pipeline, delivery_service)

    adapter = WeixinAdapter(
        message_handler=event_handler,
        account_id=config.weixin_app_id,
        token=config.weixin_app_secret,
    )

    # -------------------------------------------------------------------------
    # Webhook endpoint (for WeChat push mode — requires public URL)
    # -------------------------------------------------------------------------

    class WeixinWebhookBody(BaseModel):
        """Weixin webhook payload (encrypted)."""
        encrypt: str | None = None
        msg_signature: str | None = None
        timestamp: str | None = None
        nonce: str | None = None

        model_config = {"extra": "ignore"}

    @router.post("/webhook")
    async def weixin_webhook(request: Request, body: dict[str, Any] = None):
        """Receive WeChat webhook events.

        WeChat sends encrypted payloads. For simplicity, we accept plaintext
        JSON payloads in development mode. For production, implement AES
        decryption using your WeChat token + encodingAESKey.

        Query params (for verification):
            - msg_signature: WeChat signature
            - timestamp: Event timestamp
            - nonce: Random nonce
        """
        try:
            if body is None:
                body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")

        logger.info(f"[WEIXIN_WEBHOOK] Received event: {body}")

        # Handle echo verification challenge
        if "echostr" in body:
            # WeChat verification handshake — return the echostr
            import base64
            echostr = body.get("echostr", "")
            try:
                decrypted = base64.b64decode(echostr)
                return {"echostr": decrypted.decode("utf-8")}
            except Exception:
                return {"echostr": echostr}

        # Forward to the adapter's handler
        # Note: For webhook mode, the message is already normalized in the
        # webhook handler. We need to convert raw body to InboundMessage.
        try:
            normalizer = MessageNormalizer()
            message = normalizer.normalize_weixin(body)
            await event_handler(message)
        except Exception as exc:
            logger.exception(f"[WEIXIN_WEBHOOK] Error handling message: {exc}")

        return {"ret": 0}

    # -------------------------------------------------------------------------
    # Health check
    # -------------------------------------------------------------------------

    @router.get("/health")
    async def weixin_health():
        """Health check endpoint."""
        return {"status": "ok", "platform": "weixin"}

    return router