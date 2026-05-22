"""FastAPI webhook integration for Feishu Adapter.

This module provides FastAPI integration for the FeishuAdapter.
Requires fastapi and uvicorn to be installed separately:

    pip install fastapi uvicorn

Usage (recommended — builds all dependencies automatically):
    python -c "
    from musegent.gateway.adapters.feishu_webhook import app
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=8000)
    "

Or with uvicorn CLI (requires DEFAULT_APP to be set):
    uvicorn musegent.gateway.adapters.feishu_webhook:app --host 0.0.0.0 --port 8000

Or programmatically with custom dependencies:
    from musegent.gateway.adapters.feishu_webhook import create_feishu_app
    from musegent.gateway.intake.pipeline import IntakePipeline
    from musegent.gateway.delivery import Delivery
    from musegent.storage.record_store import RecordStore

    store = RecordStore()
    pipeline = IntakePipeline(store=store)
    delivery = Delivery()
    app = create_feishu_app(pipeline, delivery)
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Try to import FastAPI; if not available, the create function will raise ImportError
try:
    from fastapi import FastAPI, Request, HTTPException
    from fastapi.responses import JSONResponse
except ImportError:  # pragma: no cover
    FastAPI = None  # type: ignore[assignment, misc]

from musegent.gateway.adapters.feishu_adapter import FeishuAdapter
from musegent.gateway.delivery import Delivery
from musegent.gateway.intake.pipeline import IntakePipeline


def create_feishu_app(
    intake_pipeline: IntakePipeline,
    delivery: Delivery,
) -> FastAPI:
    """Create a FastAPI app that handles Feishu webhook events.

    Args:
        intake_pipeline: Configured IntakePipeline instance.
        delivery: Configured Delivery instance.

    Returns:
        Configured FastAPI app ready to mount with uvicorn.

    Raises:
        ImportError: If fastapi is not installed.
    """
    if FastAPI is None:
        raise ImportError(
            "fastapi is required for webhook mode. "
            "Install it with: pip install fastapi uvicorn"
        )

    app = FastAPI(title="MuseGent Feishu Gateway")
    delivery_service = delivery.get_service("feishu")

    async def handle_message(message):
        """Inner handler: process message through intake and deliver result."""
        result = await intake_pipeline.process(message)

        if result.should_deliver and result.reply_text:
            ok = await delivery_service.deliver(
                session_key=message.session_key,
                text=result.reply_text,
                metadata={"reply_message_id": message.raw.get("message_id")},
            )
            if not ok:
                logger.error(f"Failed to deliver reply to {message.session_key}")
        return result

    adapter = FeishuAdapter(message_handler=handle_message)

    @app.get("/health")
    async def health():
        """Health check endpoint."""
        return {"status": "ok", "platform": "feishu"}

    @app.get("/feishu/events/verify")
    async def verify(request: Request):
        """Handle Feishu URL verification challenge (GET request)."""
        challenge = request.query_params.get("challenge", "")
        return {"challenge": challenge}

    @app.post("/feishu/events")
    async def events(request: Request):
        """Handle incoming Feishu events (POST request)."""
        try:
            payload = await request.json()
        except Exception as exc:
            logger.error(f"Failed to parse Feishu event: {exc}")
            raise HTTPException(status_code=400, detail="Invalid JSON")

        try:
            result = await adapter.handle_raw_payload(payload)
            return JSONResponse(result)
        except ValueError as exc:
            logger.error(f"Invalid Feishu payload: {exc}")
            raise HTTPException(status_code=400, detail=str(exc))

    return app


# ---------------------------------------------------------------------------
# Module-level default app (built eagerly so uvicorn CLI works)
# ---------------------------------------------------------------------------

_default_app = None


def _get_default_app():
    """Lazily build and return the default app (singleton)."""
    global _default_app
    if _default_app is None:
        from musegent.storage.record_store import RecordStore
        from musegent.gateway.intake.pipeline import IntakePipeline
        from musegent.gateway.delivery import Delivery

        store = RecordStore()
        pipeline = IntakePipeline(store=store)
        delivery = Delivery()
        _default_app = create_feishu_app(pipeline, delivery)
    return _default_app


class _AppProxy:
    """Proxy object that lazily builds the app on first attribute access."""

    def __getattr__(self, name):
        return getattr(_get_default_app(), name)


#: Module-level attribute so `uvicorn ...:app` can find the ASGI app
app = _AppProxy()

