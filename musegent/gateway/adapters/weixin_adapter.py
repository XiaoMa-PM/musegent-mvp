"""Weixin Adapter for MuseGent Gateway layer.

Receives events from WeChat via Tencent's iLink Bot API (长轮询模式).
Per PROJECT_RULES §4.1, adapters connect to platforms, receive raw events,
parse fields, and hand off to normalizer. They do NOT contain business logic.

iLink API reference:
  - Long-poll getupdates: POST /ilink/bot/getupdates
  - Send message: POST /ilink/bot/sendmessage
  - Get config (typing ticket): POST /ilink/bot/getconfig

Usage:
    from musegent.gateway.adapters.weixin_adapter import WeixinAdapter, run_weixin_bot

    async def on_message(message):
        ...

    adapter = WeixinAdapter(message_handler=on_message)
    await adapter.run()  # blocking long-poll loop
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import secrets
import struct
import time
from typing import Any, Callable, Awaitable, Optional

import httpx

from musegent.config import config
from musegent.gateway.normalizer import MessageNormalizer, InboundMessage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# iLink API constants
# ---------------------------------------------------------------------------

ILINK_BASE_URL = "https://ilinkai.weixin.qq.com"
ILINK_APP_ID = "bot"
CHANNEL_VERSION = "2.2.0"
ILINK_APP_CLIENT_VERSION = (2 << 16) | (2 << 8) | 0

EP_GET_UPDATES = "ilink/bot/getupdates"
EP_SEND_MESSAGE = "ilink/bot/sendmessage"
EP_SEND_TYPING = "ilink/bot/sendtyping"
EP_GET_CONFIG = "ilink/bot/getconfig"

LONG_POLL_TIMEOUT_MS = 35_000
API_TIMEOUT_MS = 15_000
CONFIG_TIMEOUT_MS = 10_000

MAX_CONSECUTIVE_FAILURES = 3
RETRY_DELAY_SECONDS = 2

ITEM_TEXT = 1
MSG_TYPE_BOT = 2
MSG_STATE_FINISH = 2
TYPING_START = 1
TYPING_STOP = 2


# ---------------------------------------------------------------------------
# Crypto helpers
# ---------------------------------------------------------------------------

def _aes128_ecb_decrypt(ciphertext: bytes, key: bytes) -> bytes:
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    cipher = Cipher(algorithms.AES(key), modes.ECB(), backend=default_backend())
    decryptor = cipher.decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    if not padded:
        return padded
    pad_len = padded[-1]
    if 1 <= pad_len <= 16 and padded.endswith(bytes([pad_len]) * pad_len):
        return padded[:-pad_len]
    return padded


def _parse_aes_key(aes_key_b64: str) -> bytes:
    decoded = base64.b64decode(aes_key_b64)
    if len(decoded) == 16:
        return decoded
    if len(decoded) == 32:
        text = decoded.decode("ascii", errors="ignore")
        if text and all(ch in "0123456789abcdefABCDEF" for ch in text):
            return bytes.fromhex(text)
    raise ValueError(f"unexpected aes_key format ({len(decoded)} decoded bytes)")


def _random_wechat_uin() -> str:
    value = struct.unpack(">I", secrets.token_bytes(4))[0]
    return base64.b64encode(str(value).encode("utf-8")).decode("ascii")


def _json_dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _headers(token: Optional[str], body: str) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "AuthorizationType": "ilink_bot_token",
        "Content-Length": str(len(body.encode("utf-8"))),
        "X-WECHAT-UIN": _random_wechat_uin(),
        "iLink-App-Id": ILINK_APP_ID,
        "iLink-App-ClientVersion": str(ILINK_APP_CLIENT_VERSION),
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


# ---------------------------------------------------------------------------
# WeixinAdapter
# ---------------------------------------------------------------------------

class WeixinAdapter:
    """Receives events from WeChat iLink Bot API and converts to InboundMessage.

    Uses long-polling (getupdates) to receive inbound messages and
    sends outbound messages via sendmessage API.

    Usage:
        async def handle(message: InboundMessage):
            # process through intake pipeline
            ...

        adapter = WeixinAdapter(
            message_handler=handle,
            account_id="my-bot-account",
            token="your-bot-token",
            base_url="https://ilinkai.weixin.qq.com",
        )
        await adapter.run()  # blocking
    """

    def __init__(
        self,
        message_handler: Callable[[InboundMessage], Awaitable[Any]],
        normalizer: MessageNormalizer | None = None,
        account_id: str | None = None,
        token: str | None = None,
        base_url: str | None = None,
        app_id: str | None = None,
        app_secret: str | None = None,
    ) -> None:
        """Initialize the Weixin adapter.

        Args:
            message_handler: Async callback for each validated inbound message.
            normalizer: MessageNormalizer instance (creates one if None).
            account_id: iLink account ID (falls back to config).
            token: iLink bot token (falls back to config).
            base_url: iLink API base URL (falls back to default).
            app_id: Weixin app ID (falls back to config).
            app_secret: Weixin app secret (falls back to config).
        """
        self._handler = message_handler
        self._normalizer = normalizer or MessageNormalizer()
        self._account_id = account_id or config.weixin_app_id or ""
        self._token = token or config.weixin_app_secret or ""
        self._base_url = base_url or ILINK_BASE_URL
        self._app_id = app_id or config.weixin_app_id
        self._app_secret = app_secret or config.weixin_app_secret

        self._running = False
        self._sync_buf = ""
        self._client: httpx.AsyncClient | None = None
        self._consecutive_failures = 0

    # -------------------------------------------------------------------------
    # Long-poll run loop
    # -------------------------------------------------------------------------

    async def run(self) -> None:
        """Start the long-poll loop (blocking — runs forever)."""
        self._running = True
        self._client = httpx.AsyncClient(timeout=60.0)

        logger.info("[WEIXIN] Starting iLink long-poll bot (account=%s)", self._account_id)

        while self._running:
            try:
                await self._long_poll()
                self._consecutive_failures = 0
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("[WEIXIN] Long-poll error: %s", exc)
                self._consecutive_failures += 1

                if self._consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    delay = RETRY_DELAY_SECONDS * (self._consecutive_failures - 1)
                    logger.info("[WEIXIN] Too many failures, backing off %ds", delay)
                    await asyncio.sleep(delay)
                else:
                    await asyncio.sleep(RETRY_DELAY_SECONDS)

        if self._client:
            await self._client.aclose()
            self._client = None

    async def stop(self) -> None:
        """Stop the long-poll loop."""
        self._running = False

    async def _long_poll(self) -> None:
        """Fetch updates from iLink and dispatch each message."""
        body = _json_dumps({"get_updates_buf": self._sync_buf})
        headers = _headers(self._token, body)
        url = f"{self._base_url.rstrip('/')}/{EP_GET_UPDATES}"

        async with self._client or httpx.AsyncClient() as client:
            resp = await client.post(
                url,
                data=body,
                headers=headers,
                timeout=LONG_POLL_TIMEOUT_MS / 1000,
            )

        if resp.status_code != 200:
            raise RuntimeError(f"iLink HTTP {resp.status_code}: {resp.text[:200]}")

        data = resp.json()
        ret = data.get("ret", 0)
        if ret != 0:
            logger.warning("[WEIXIN] getupdates ret=%d: %s", ret, data)
            await asyncio.sleep(5)
            return

        msgs = data.get("msgs", [])
        self._sync_buf = data.get("get_updates_buf", "")

        for raw_msg in msgs:
            await self._dispatch_message(raw_msg)

    async def _dispatch_message(self, raw_msg: dict[str, Any]) -> None:
        """Parse an inbound message and invoke the handler."""
        try:
            msg_type = raw_msg.get("msg_type", 0)
            # Filter out non-user messages (e.g., bot's own messages)
            if msg_type != 1:  # Not a user message
                return

            from_user = raw_msg.get("from_user_id", raw_msg.get("wxid", ""))
            to_user = raw_msg.get("to_user_id", raw_msg.get("to_wxid", ""))
            msg_id = str(raw_msg.get("msg_id", ""))
            create_time = int(raw_msg.get("create_time", 0) or 0)

            # Extract text content
            text = ""
            item_list = raw_msg.get("item_list", [])
            for item in item_list:
                if item.get("type") == ITEM_TEXT:
                    text_item = item.get("text_item", {})
                    text = text_item.get("text", "").strip()
                    break

            if not text:
                # Fallback: raw content field
                content = raw_msg.get("content", "")
                if isinstance(content, str):
                    try:
                        content = json.loads(content)
                    except Exception:
                        pass
                if isinstance(content, dict):
                    text = content.get("text", content.get("content", "")).strip()
                else:
                    text = str(content).strip()

            if not text:
                logger.debug("[WEIXIN] Skipping empty message msg_id=%s", msg_id)
                return

            # Build payload for normalizer
            payload = {
                "msg_id": msg_id,
                "wxid": from_user,
                "to_wxid": to_user,
                "content": text,
                "create_time": create_time,
            }

            message = self._normalizer.normalize_weixin(payload)
            logger.info("[WEIXIN] Received: %s", text[:50])

            await self._handler(message)

        except Exception as exc:
            logger.exception(f"[WEIXIN] Error dispatching message: {exc}")

    # -------------------------------------------------------------------------
    # Outbound: send reply
    # -------------------------------------------------------------------------

    async def send_text(
        self,
        to_user_id: str,
        text: str,
        context_token: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a text message to a WeChat user via iLink API.

        Args:
            to_user_id: WeChat user ID to send to.
            text: Text content.
            context_token: Optional context token from getupdates for session.
            client_id: Optional client ID for idempotency.

        Returns:
            Raw API response dict.
        """
        if not self._client:
            self._client = httpx.AsyncClient(timeout=30.0)

        client_id = client_id or f"musegent-{int(time.time() * 1000)}"
        message: dict[str, Any] = {
            "from_user_id": "",
            "to_user_id": to_user_id,
            "client_id": client_id,
            "message_type": MSG_TYPE_BOT,
            "message_state": MSG_STATE_FINISH,
            "item_list": [{"type": ITEM_TEXT, "text_item": {"text": text}}],
        }
        if context_token:
            message["context_token"] = context_token

        body = _json_dumps({"msg": message, "base_info": {"channel_version": CHANNEL_VERSION}})
        headers = _headers(self._token, body)
        url = f"{self._base_url.rstrip('/')}/{EP_SEND_MESSAGE}"

        resp = await self._client.post(url, data=body, headers=headers, timeout=API_TIMEOUT_MS / 1000)
        if resp.status_code != 200:
            raise RuntimeError(f"iLink send HTTP {resp.status_code}: {resp.text[:200]}")

        return resp.json()

    async def send_typing(
        self,
        to_user_id: str,
        typing_ticket: str,
        status: int = TYPING_START,
    ) -> None:
        """Send a typing indicator to a WeChat user."""
        if not self._client:
            self._client = httpx.AsyncClient(timeout=30.0)

        body = _json_dumps({
            "ilink_user_id": to_user_id,
            "typing_ticket": typing_ticket,
            "status": status,
        })
        headers = _headers(self._token, body)
        url = f"{self._base_url.rstrip('/')}/{EP_SEND_TYPING}"

        try:
            resp = await self._client.post(url, data=body, headers=headers, timeout=CONFIG_TIMEOUT_MS / 1000)
            resp.raise_for_status()
        except Exception as exc:
            logger.debug("[WEIXIN] send_typing failed: %s", exc)

    # -------------------------------------------------------------------------
    # Context token management (for reply correlation)
    # -------------------------------------------------------------------------

    def _extract_context_token(self, raw_msg: dict[str, Any]) -> str | None:
        """Extract context_token from an inbound message for reply correlation."""
        return raw_msg.get("context_token") or raw_msg.get("ctx")


# ---------------------------------------------------------------------------
# Convenience runner (for CLI / direct execution)
# ---------------------------------------------------------------------------

async def _default_handler(message: InboundMessage) -> None:
    """Default handler that prints inbound messages."""
    print(f"[WEIXIN] {message.content}")


def run_weixin_bot(
    account_id: str | None = None,
    token: str | None = None,
    base_url: str | None = None,
    app_id: str | None = None,
    app_secret: str | None = None,
    message_handler: Callable[[InboundMessage], Awaitable[Any]] | None = None,
) -> None:
    """Run the Weixin bot (blocking — runs forever).

    Args:
        account_id: iLink account ID (falls back to config).
        token: iLink bot token (falls back to config).
        base_url: iLink API base URL (falls back to default).
        app_id: Weixin app ID (falls back to config).
        app_secret: Weixin app secret (falls back to config).
        message_handler: Custom async handler (uses default printer if None).
    """
    import asyncio

    account_id = account_id or config.weixin_app_id
    token = token or config.weixin_app_secret

    if not account_id or not token:
        raise RuntimeError(
            "Weixin credentials not configured. "
            "Set WEIXIN_APP_ID and WEIXIN_APP_SECRET in .env."
        )

    handler = message_handler or _default_handler
    adapter = WeixinAdapter(
        message_handler=handler,
        account_id=account_id,
        token=token,
        base_url=base_url,
        app_id=app_id,
        app_secret=app_secret,
    )

    try:
        asyncio.run(adapter.run())
    except KeyboardInterrupt:
        logger.info("[WEIXIN] Bot stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_weixin_bot()