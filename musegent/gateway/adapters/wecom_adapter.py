"""WeCom Adapter for MuseGent Gateway layer.

Receives events from Enterprise WeChat (企业微信) via WebSocket long connection.
Per PROJECT_RULES §4.1, adapters connect to platforms, receive raw events,
parse fields, and hand off to normalizer. They do NOT contain business logic.

WeCom AI Bot WebSocket gateway:
  - Endpoint: wss://openws.work.weixin.qq.com
  - Auth: aibot_subscribe with bot_id + secret
  - Receive: aibot_msg_callback events
  - Send: aibot_send_msg / aibot_respond_msg
  - Heartbeat: ping every 30s

Usage:
    from musegent.gateway.adapters.wecom_adapter import WeComAdapter, run_wecom_bot

    async def on_message(message):
        ...

    adapter = WeComAdapter(message_handler=on_message, bot_id="...", secret="...")
    asyncio.run(adapter.run())
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable, Dict, List, Optional

try:
    import aiohttp
    AIOHTTP_AVAILABLE = True
except ImportError:
    aiohttp = None
    AIOHTTP_AVAILABLE = False

try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    httpx = None
    HTTPX_AVAILABLE = False

from musegent.config import config
from musegent.gateway.normalizer import MessageNormalizer, InboundMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# WeCom WebSocket constants
# ---------------------------------------------------------------------------

DEFAULT_WS_URL = "wss://openws.work.weixin.qq.com"

APP_CMD_SUBSCRIBE = "aibot_subscribe"
APP_CMD_CALLBACK = "aibot_msg_callback"
APP_CMD_LEGACY_CALLBACK = "aibot_callback"
APP_CMD_EVENT_CALLBACK = "aibot_event_callback"
APP_CMD_SEND = "aibot_send_msg"
APP_CMD_RESPONSE = "aibot_respond_msg"
APP_CMD_PING = "ping"

CALLBACK_COMMANDS = {APP_CMD_CALLBACK, APP_CMD_LEGACY_CALLBACK}
NON_RESPONSE_COMMANDS = CALLBACK_COMMANDS | {APP_CMD_EVENT_CALLBACK}

MAX_MESSAGE_LENGTH = 4000
CONNECT_TIMEOUT_SECONDS = 20.0
REQUEST_TIMEOUT_SECONDS = 15.0
HEARTBEAT_INTERVAL_SECONDS = 30.0
RECONNECT_BACKOFF = [2, 5, 10, 30, 60]


def check_wecom_requirements() -> bool:
    """Check if WeCom runtime dependencies are available."""
    return AIOHTTP_AVAILABLE and HTTPX_AVAILABLE


# ---------------------------------------------------------------------------
# WeComAdapter
# ---------------------------------------------------------------------------

class WeComAdapter:
    """Receives events from Enterprise WeChat via WebSocket and converts to InboundMessage.

    Uses the WeCom AI Bot WebSocket gateway for bidirectional messaging.

    Usage:
        async def handle(message: InboundMessage):
            ...

        adapter = WeComAdapter(
            message_handler=handle,
            bot_id="your-bot-id",
            secret="your-secret",
        )
        asyncio.run(adapter.run())
    """

    def __init__(
        self,
        message_handler: Callable[[InboundMessage], Awaitable[Any]],
        normalizer: MessageNormalizer | None = None,
        bot_id: str | None = None,
        secret: str | None = None,
        websocket_url: str | None = None,
        dm_policy: str = "open",
        allow_from: List[str] | None = None,
        group_policy: str = "open",
        group_allow_from: List[str] | None = None,
    ) -> None:
        """Initialize the WeCom adapter.

        Args:
            message_handler: Async callback for each validated inbound message.
            normalizer: MessageNormalizer instance (creates one if None).
            bot_id: WeCom bot ID (falls back to config WECOM_BOT_ID).
            secret: WeCom bot secret (falls back to config WECOM_BOT_SECRET).
            websocket_url: WebSocket gateway URL (uses default if None).
            dm_policy: DM policy — "open", "allowlist", or "disabled".
            allow_from: List of allowed user IDs for DM.
            group_policy: Group policy — "open", "allowlist", or "disabled".
            group_allow_from: List of allowed group IDs.
        """
        self._handler = message_handler
        self._normalizer = normalizer or MessageNormalizer()

        self._bot_id = bot_id or config.wecom_bot_id or config.wecom_app_id or ""
        self._secret = secret or config.wecom_bot_secret or config.wecom_app_secret or ""
        self._ws_url = websocket_url or config.wecom_websocket_url or DEFAULT_WS_URL

        self._dm_policy = dm_policy
        self._allow_from = allow_from or []
        self._group_policy = group_policy
        self._group_allow_from = group_allow_from or []

        self._running = False
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._session: Optional[aiohttp.ClientSession] = None
        self._http_client: Optional[httpx.AsyncClient] = None
        self._listen_task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._pending_responses: Dict[str, asyncio.Future] = {}
        self._device_id = uuid.uuid4().hex

    # -------------------------------------------------------------------------
    # Connection lifecycle
    # -------------------------------------------------------------------------

    async def run(self) -> None:
        """Start the WeCom bot (blocking — runs forever)."""
        if not AIOHTTP_AVAILABLE:
            raise RuntimeError("WeCom requires aiohttp. Install: pip install aiohttp")
        if not HTTPX_AVAILABLE:
            raise RuntimeError("WeCom requires httpx. Install: pip install httpx")
        if not self._bot_id or not self._secret:
            raise RuntimeError(
                "WeCom credentials not configured. "
                "Set WECOM_BOT_ID and WECOM_BOT_SECRET in .env."
            )

        self._running = True
        self._http_client = httpx.AsyncClient(timeout=30.0, follow_redirects=True)

        logger.info("[WECOM] Starting Enterprise WeChat bot (bot_id=%s)", self._bot_id)

        backoff_idx = 0
        while self._running:
            try:
                await self._open_connection()
                backoff_idx = 0
                self._listen_task = asyncio.create_task(self._listen_loop())
                self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
                await asyncio.gather(self._listen_task, self._heartbeat_task)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                if not self._running:
                    return
                logger.warning("[WECOM] WebSocket error: %s", exc)
                delay = RECONNECT_BACKOFF[min(backoff_idx, len(RECONNECT_BACKOFF) - 1)]
                backoff_idx += 1
                await asyncio.sleep(delay)

        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    async def stop(self) -> None:
        """Stop the WeCom bot."""
        self._running = False
        if self._ws and not self._ws.closed:
            await self._ws.close()
        if self._listen_task:
            self._listen_task.cancel()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()

    async def _open_connection(self) -> None:
        """Open and authenticate a WebSocket connection."""
        self._session = aiohttp.ClientSession(trust_env=True)
        self._ws = await self._session.ws_connect(
            self._ws_url,
            heartbeat=HEARTBEAT_INTERVAL_SECONDS * 2,
            timeout=CONNECT_TIMEOUT_SECONDS,
        )

        # Authenticate
        req_id = self._new_req_id("subscribe")
        await self._send_json({
            "cmd": APP_CMD_SUBSCRIBE,
            "headers": {"req_id": req_id},
            "body": {
                "bot_id": self._bot_id,
                "secret": self._secret,
                "device_id": self._device_id,
            },
        })

        auth_payload = await self._wait_for_handshake(req_id)
        errcode = auth_payload.get("errcode", 0)
        if errcode not in (0, None):
            errmsg = auth_payload.get("errmsg", "authentication failed")
            raise RuntimeError(f"{errmsg} (errcode={errcode})")

        logger.info("[WECOM] Connected and authenticated")

    async def _wait_for_handshake(self, req_id: str) -> Dict[str, Any]:
        """Wait for the subscribe acknowledgement."""
        if not self._ws:
            raise RuntimeError("WebSocket not initialized")

        deadline = asyncio.get_running_loop().time() + CONNECT_TIMEOUT_SECONDS
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for WeCom subscribe acknowledgement")

            msg = await asyncio.wait_for(self._ws.receive(), timeout=remaining)
            if msg.type == aiohttp.WSMsgType.TEXT:
                payload = self._parse_json(msg.data)
                if not payload:
                    continue
                if payload.get("cmd") == APP_CMD_PING:
                    continue
                if self._payload_req_id(payload) == req_id:
                    return payload
                logger.debug("[WECOM] Ignoring pre-auth payload: %s", payload.get("cmd"))
            elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                raise RuntimeError("WeCom websocket closed during authentication")

    async def _listen_loop(self) -> None:
        """Read websocket events forever."""
        while self._running:
            try:
                msg = await self._ws.receive()
                if msg.type == aiohttp.WSMsgType.TEXT:
                    payload = self._parse_json(msg.data)
                    if payload:
                        await self._dispatch_payload(payload)
                elif msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    raise RuntimeError("WeCom websocket closed")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not self._running:
                    return
                logger.warning("[WECOM] Listen error: %s", exc)
                raise

    async def _heartbeat_loop(self) -> None:
        """Send periodic pings to keep connection alive."""
        try:
            while self._running:
                await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
                if not self._ws or self._ws.closed:
                    continue
                try:
                    await self._send_json({
                        "cmd": APP_CMD_PING,
                        "headers": {"req_id": self._new_req_id("ping")},
                        "body": {},
                    })
                except Exception as exc:
                    logger.debug("[WECOM] Heartbeat failed: %s", exc)
        except asyncio.CancelledError:
            pass

    async def _dispatch_payload(self, payload: Dict[str, Any]) -> None:
        """Route inbound websocket payloads."""
        req_id = self._payload_req_id(payload)
        cmd = str(payload.get("cmd") or "")

        # Check if this is a response to a pending request
        if req_id and req_id in self._pending_responses and cmd not in NON_RESPONSE_COMMANDS:
            future = self._pending_responses.get(req_id)
            if future and not future.done():
                future.set_result(payload)
            return

        if cmd in CALLBACK_COMMANDS:
            await self._on_message(payload)
            return
        if cmd in {APP_CMD_PING, APP_CMD_EVENT_CALLBACK}:
            return

        logger.debug("[WECOM] Ignoring websocket payload: %s", cmd or payload)

    async def _send_json(self, payload: Dict[str, Any]) -> None:
        """Send a JSON frame over the WebSocket."""
        if not self._ws or self._ws.closed:
            raise RuntimeError("WeCom websocket is not connected")
        await self._ws.send_json(payload)

    async def _send_request(self, cmd: str, body: Dict[str, Any], timeout: float = REQUEST_TIMEOUT_SECONDS) -> Dict[str, Any]:
        """Send a request and await the correlated response."""
        if not self._ws or self._ws.closed:
            raise RuntimeError("WeCom websocket is not connected")

        req_id = self._new_req_id(cmd)
        future = asyncio.get_running_loop().create_future()
        self._pending_responses[req_id] = future
        try:
            await self._send_json({"cmd": cmd, "headers": {"req_id": req_id}, "body": body})
            response = await asyncio.wait_for(future, timeout=timeout)
            return response
        finally:
            self._pending_responses.pop(req_id, None)

    @staticmethod
    def _new_req_id(prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex}"

    @staticmethod
    def _payload_req_id(payload: Dict[str, Any]) -> str:
        headers = payload.get("headers")
        if isinstance(headers, dict):
            return str(headers.get("req_id") or "")
        return ""

    @staticmethod
    def _parse_json(raw: Any) -> Optional[Dict[str, Any]]:
        try:
            payload = json.loads(raw)
        except Exception:
            logger.debug("Failed to parse WeCom payload: %r", raw)
            return None
        return payload if isinstance(payload, dict) else None

    # -------------------------------------------------------------------------
    # Inbound message handling
    # -------------------------------------------------------------------------

    async def _on_message(self, payload: Dict[str, Any]) -> None:
        """Process an inbound WeCom message callback."""
        body = payload.get("body", {})
        if not isinstance(body, dict):
            return

        msg_id = str(body.get("msgid") or self._payload_req_id(payload) or uuid.uuid4().hex)
        sender = body.get("from", {}) if isinstance(body.get("from"), dict) else {}
        sender_id = str(sender.get("userid") or "").strip()
        chat_id = str(body.get("chatid") or sender_id).strip()

        if not chat_id:
            logger.debug("[WECOM] Missing chat id, skipping message")
            return

        is_group = str(body.get("chattype") or "").lower() == "group"

        # Policy checks
        if is_group:
            if self._group_policy != "open" and chat_id not in self._group_allow_from:
                logger.debug("[WECOM] Group %s not in allowlist", chat_id)
                return
        else:
            if self._dm_policy == "disabled" or (
                self._dm_policy == "allowlist" and sender_id not in self._allow_from
            ):
                logger.debug("[WECOM] DM sender %s blocked by policy", sender_id)
                return

        # Extract text
        text, reply_text = self._extract_text(body)
        if not text and not reply_text:
            logger.debug("[WECOM] Empty message skipped")
            return

        # Build payload for normalizer
        payload_dict = {
            "msg_id": msg_id,
            "wxid": sender_id,
            "to_wxid": chat_id,
            "content": text or reply_text or "",
            "create_time": int(datetime.now().timestamp()),
            "is_group": is_group,
            "reply_text": reply_text,
        }

        message = self._normalizer.normalize_weixin(payload_dict)
        logger.info("[WECOM] Received: %s", text[:50] if text else reply_text[:50])

        await self._handler(message)

    @staticmethod
    def _extract_text(body: Dict[str, Any]) -> tuple[str, Optional[str]]:
        """Extract plain text and quoted text from a WeCom callback payload."""
        text_parts: List[str] = []
        reply_text: Optional[str] = None
        msgtype = str(body.get("msgtype") or "").lower()

        if msgtype == "mixed":
            mixed = body.get("mixed", {})
            items = mixed.get("msg_item", []) if isinstance(mixed.get("msg_item"), list) else []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if str(item.get("msgtype") or "").lower() == "text":
                    text_block = item.get("text", {})
                    content = str(text_block.get("content") or "").strip()
                    if content:
                        text_parts.append(content)
        else:
            text_block = body.get("text") if isinstance(body.get("text"), dict) else {}
            content = str(text_block.get("content") or "").strip()
            if content:
                text_parts.append(content)

            if msgtype == "voice":
                voice_block = body.get("voice", {})
                voice_text = str(voice_block.get("content") or "").strip()
                if voice_text:
                    text_parts.append(voice_text)

            if msgtype == "appmsg":
                appmsg = body.get("appmsg", {})
                title = str(appmsg.get("title") or "").strip()
                if title:
                    text_parts.append(title)

        # Quote (reply context)
        quote = body.get("quote") if isinstance(body.get("quote"), dict) else {}
        quote_type = str(quote.get("msgtype") or "").lower()
        if quote_type == "text":
            quote_text = quote.get("text", {})
            if isinstance(quote_text, dict):
                reply_text = str(quote_text.get("content") or "").strip() or None
        elif quote_type == "voice":
            quote_voice = quote.get("voice", {})
            reply_text = str(quote_voice.get("content") or "").strip() or None

        return "\n".join(part for part in text_parts if part).strip(), reply_text

    # -------------------------------------------------------------------------
    # Outbound: send reply
    # -------------------------------------------------------------------------

    async def send_text(
        self,
        to_user_id: str,
        text: str,
        reply_to_req_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a text message to a WeCom user.

        Args:
            to_user_id: User ID to send to.
            text: Text content.
            reply_to_req_id: Optional req_id from the inbound message to reply to.

        Returns:
            Raw API response dict.
        """
        # Split text into chunks if needed (WeCom limit ~4000 chars)
        chunks = self._split_text_chunks(text)

        results = []
        for i, chunk in enumerate(chunks):
            if reply_to_req_id and i == 0:
                # Only reply to the first chunk
                body = {
                    "msg": {
                        "to_user_id": to_user_id,
                        "msgid": f"musegent-{uuid.uuid4().hex}",
                        "msgtype": "text",
                        "text": {"content": chunk},
                    }
                }
                result = await self._send_request(APP_CMD_RESPONSE, body)
            else:
                body = {
                    "msg": {
                        "to_user_id": to_user_id,
                        "msgid": f"musegent-{uuid.uuid4().hex}",
                        "msgtype": "text",
                        "text": {"content": chunk},
                    }
                }
                result = await self._send_request(APP_CMD_SEND, body)
            results.append(result)

        return results[-1] if results else {}

    @staticmethod
    def _split_text_chunks(text: str, max_len: int = MAX_MESSAGE_LENGTH) -> List[str]:
        """Split text into chunks that fit within WeCom's message limit."""
        if len(text) <= max_len:
            return [text]

        chunks = []
        lines = text.split("\n")
        current = ""
        for line in lines:
            if len(current) + len(line) + 1 <= max_len:
                current = f"{current}\n{line}" if current else line
            else:
                if current:
                    chunks.append(current)
                current = line
        if current:
            chunks.append(current)
        return chunks


# ---------------------------------------------------------------------------
# Convenience runner
# ---------------------------------------------------------------------------

def run_wecom_bot(
    bot_id: str | None = None,
    secret: str | None = None,
    websocket_url: str | None = None,
    message_handler: Callable[[InboundMessage], Awaitable[Any]] | None = None,
) -> None:
    """Run the WeCom bot (blocking — runs forever)."""
    import asyncio

    bot_id = bot_id or config.wecom_bot_id or config.wecom_app_id
    secret = secret or config.wecom_bot_secret or config.wecom_app_secret

    if not bot_id or not secret:
        raise RuntimeError(
            "WeCom credentials not configured. "
            "Set WECOM_BOT_ID and WECOM_BOT_SECRET (or WECOM_APP_ID/WECOM_APP_SECRET) in .env."
        )

    async def default_handler(message: InboundMessage) -> None:
        print(f"[WECOM] {message.content}")

    handler = message_handler or default_handler
    adapter = WeComAdapter(
        message_handler=handler,
        bot_id=bot_id,
        secret=secret,
        websocket_url=websocket_url,
    )

    try:
        asyncio.run(adapter.run())
    except KeyboardInterrupt:
        logger.info("[WECOM] Bot stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_wecom_bot()