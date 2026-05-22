"""Delivery module for MuseGent Gateway layer.

Formats structured results into platform-native responses and
sends them back to the user. Per PROJECT_RULES §4.1, delivery
is part of Gateway and does NOT contain business logic.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

import httpx

from musegent.config import config

if TYPE_CHECKING:
    from musegent.core.data import CaptureResult


logger = logging.getLogger(__name__)


class DeliveryService(ABC):
    """Abstract delivery service for sending responses."""

    @abstractmethod
    async def deliver(self, session_key: str, text: str, metadata: dict[str, Any] | None = None) -> bool:
        """Send a text response to the session.

        Args:
            session_key: The session to reply in.
            text: Formatted response text.
            metadata: Optional delivery metadata (e.g., message_id to reply to).

        Returns:
            True if delivery succeeded, False otherwise.
        """
        ...


class FeishuDelivery(DeliveryService):
    """Delivers responses to Feishu users via the Feishu API.

    Uses the Feishu Send Message API:
      POST https://open.feishu.cn/open-apis/im/v1/messages
    """

    def __init__(self, app_id: str | None = None, app_secret: str | None = None) -> None:
        """Initialize Feishu delivery.

        Args:
            app_id: Feishu app ID (falls back to config).
            app_secret: Feishu app secret (falls back to config).
        """
        self._app_id = app_id or config.feishu_app_id
        self._app_secret = app_secret or config.feishu_app_secret
        self._base_url = "https://open.feishu.cn/open-apis"
        self._token: str | None = None
        self._token_expiry: float = 0

    async def _get_token(self) -> str:
        """Get or refresh the Feishu tenant access token."""
        import time

        # Return cached token if still valid (with 60s buffer)
        if self._token and time.time() < self._token_expiry - 60:
            assert self._token is not None
            return self._token

        if not self._app_id or not self._app_secret:
            raise RuntimeError(
                "Feishu app credentials not configured. "
                "Set FEISHU_APP_ID and FEISHU_APP_SECRET in .env or config."
            )

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self._base_url}/auth/v3/tenant_access_token/internal",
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
            # Feishu tokens expire in 2 hours; cache with buffer
            self._token_expiry = time.time() + 7200

        assert self._token is not None
        return self._token

    async def deliver(
        self,
        session_key: str,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Send a text message to a Feishu chat.

        Args:
            session_key: Format feishu:dm:{user_id} or feishu:group:{chat_id}:{user_id}.
            text: The text content to send.
            metadata: Optional dict with "reply_message_id" for threaded replies.

        Returns:
            True if delivery succeeded.
        """
        import time

        # Parse session_key to get chat_id
        # feishu:dm:{chat_id}:{user_id} or feishu:group:{chat_id}:{user_id}
        parts = session_key.split(":")
        if len(parts) < 3:
            logger.error(f"Invalid session_key format: {session_key}")
            return False

        chat_type = parts[1]  # "dm" or "group"
        chat_id = parts[2]

        # Build request_id for idempotency
        request_id = f"msg_{int(time.time() * 1000)}"

        # receive_id_type goes in URL query param, NOT in body (Feishu API quirk)
        if chat_type == "dm":
            receive_id_type = "open_id"
        else:
            receive_id_type = "chat_id"

        payload: dict[str, Any] = {
            "receive_id": chat_id,
            "msg_type": "text",
            "content": '{"text": "' + text.replace('"', '\\"').replace("\n", "\\n") + '"}',
        }

        # Add reply-to message_id if provided (for threaded replies)
        # Only add if non-empty, otherwise Feishu rejects with confusing error
        if metadata and metadata.get("reply_message_id"):
            payload["reply_in_chat_id"] = metadata["reply_message_id"]

        try:
            token = await self._get_token()
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{self._base_url}/im/v1/messages?request_id={request_id}&receive_id_type={receive_id_type}",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=15.0,
                )

            if resp.status_code >= 400:
                print(f"[FEISHU_DELIVER] Failed ({resp.status_code}): {resp.text}")
                logger.error(f"Feishu delivery failed ({resp.status_code}): {resp.text}")
                return False

            data = resp.json()
            if data.get("code") != 0:
                print(f"[FEISHU_DELIVER] API error: {data}")
                logger.error(f"Feishu API error: {data}")
                return False

            return True

        except httpx.TimeoutException:
            print("[FEISHU_DELIVER] Timeout!")
            logger.error("Feishu delivery timed out")
            return False
        except Exception as exc:
            print(f"[FEISHU_DELIVER] Exception: {exc}")
            logger.error(f"Feishu delivery error: {exc}")
            return False


class ConsoleDelivery(DeliveryService):
    """Delivers responses to console (for CLI mode / debugging)."""

    async def deliver(
        self,
        session_key: str,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Print the response to stdout.

        Args:
            session_key: Ignored.
            text: The formatted response.
            metadata: Ignored.

        Returns:
            Always True.
        """
        print(f"\n{text}\n")
        return True


class WeixinDelivery(DeliveryService):
    """Delivers responses to WeChat users via iLink Bot API.

    Uses the iLink sendmessage endpoint:
      POST https://ilinkai.weixin.qq.com/ilink/bot/sendmessage
    """

    def __init__(
        self,
        account_id: str | None = None,
        token: str | None = None,
        base_url: str = "https://ilinkai.weixin.qq.com",
    ) -> None:
        """Initialize Weixin delivery.

        Args:
            account_id: iLink account ID (falls back to config WEIXIN_APP_ID).
            token: iLink bot token (falls back to config WEIXIN_APP_SECRET).
            base_url: iLink API base URL.
        """
        self._account_id = account_id or config.weixin_app_id or ""
        self._token = token or config.weixin_app_secret or ""
        self._base_url = base_url

    async def deliver(
        self,
        session_key: str,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Send a text message to a WeChat user.

        Args:
            session_key: Format weixin:dm:{chat_id}:{user_id}.
            text: The text content to send.
            metadata: Optional dict with "context_token" for session correlation.

        Returns:
            True if delivery succeeded.
        """
        # Parse session_key: weixin:dm:{chat_id}:{user_id}
        parts = session_key.split(":")
        if len(parts) < 4:
            logger.error(f"Invalid session_key format: {session_key}")
            return False

        to_user_id = parts[3]  # user_id from weixin:dm:{chat_id}:{user_id}
        context_token = metadata.get("context_token") if metadata else None

        try:
            from musegent.gateway.adapters.weixin_adapter import (
                WeixinAdapter,
                ILINK_BASE_URL,
                CHANNEL_VERSION,
                ITEM_TEXT,
                MSG_TYPE_BOT,
                MSG_STATE_FINISH,
                _json_dumps,
                _headers,
            )

            client_id = f"musegent-{int(time.time() * 1000)}"
            message = {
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

            import httpx
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{self._base_url}/ilink/bot/sendmessage",
                    data=body,
                    headers=headers,
                    timeout=15.0,
                )

            if resp.status_code != 200:
                logger.error(f"Weixin delivery failed ({resp.status_code}): {resp.text}")
                return False

            data = resp.json()
            ret = data.get("ret", -1)
            if ret != 0:
                logger.error(f"Weixin delivery API error: {data}")
                return False

            return True

        except Exception as exc:
            logger.error(f"Weixin delivery error: {exc}")
            return False


class WeComDelivery(DeliveryService):
    """Delivers responses to Enterprise WeChat users via WebSocket.

    Note: WeCom requires a persistent WebSocket connection. For one-shot
    delivery, we open a temporary authenticated session, send the message,
    then close. For high-frequency scenarios, keep the WeComAdapter running.
    """

    def __init__(
        self,
        bot_id: str | None = None,
        secret: str | None = None,
        websocket_url: str | None = None,
    ) -> None:
        """Initialize WeCom delivery.

        Args:
            bot_id: WeCom bot ID (falls back to config).
            secret: WeCom bot secret (falls back to config).
            websocket_url: WebSocket gateway URL.
        """
        self._bot_id = bot_id or config.wecom_bot_id or config.wecom_app_id or ""
        self._secret = secret or config.wecom_bot_secret or config.wecom_app_secret or ""
        self._ws_url = websocket_url or config.wecom_websocket_url or "wss://openws.work.weixin.qq.com"

    async def deliver(
        self,
        session_key: str,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Send a text message to a WeCom user.

        Args:
            session_key: Format wecom:dm:{chat_id}:{user_id} or wecom:group:{chat_id}:{user_id}.
            text: The text content to send.
            metadata: Optional dict with reply_req_id.

        Returns:
            True if delivery succeeded.
        """
        parts = session_key.split(":")
        if len(parts) < 4:
            logger.error(f"Invalid session_key format: {session_key}")
            return False

        to_user_id = parts[3]
        reply_to_req_id = metadata.get("reply_req_id") if metadata else None

        APP_CMD_PING = "ping"
        APP_CMD_SEND = "aibot_send_msg"
        APP_CMD_RESPONSE = "aibot_respond_msg"

        try:
            import aiohttp

            async with aiohttp.ClientSession(trust_env=True) as session:
                ws = await session.ws_connect(
                    self._ws_url,
                    heartbeat=60,
                    timeout=20,
                )
                # Authenticate
                req_id = f"send-{uuid.uuid4().hex[:8]}"
                await ws.send_json({
                    "cmd": "aibot_subscribe",
                    "headers": {"req_id": req_id},
                    "body": {
                        "bot_id": self._bot_id,
                        "secret": self._secret,
                        "device_id": uuid.uuid4().hex,
                    },
                })
                # Wait for auth response
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        payload = json.loads(msg.data)
                        if payload.get("cmd") == APP_CMD_PING:
                            continue
                        if payload.get("headers", {}).get("req_id") == req_id:
                            errcode = payload.get("errcode", 0)
                            if errcode not in (0, None):
                                logger.error(f"WeCom auth failed: {payload}")
                                return False
                            break

                # Build message
                msgid = f"musegent-{uuid.uuid4().hex}"
                if reply_to_req_id:
                    cmd = APP_CMD_RESPONSE
                    msg_payload = {
                        "msg": {
                            "to_user_id": to_user_id,
                            "msgid": msgid,
                            "msgtype": "text",
                            "text": {"content": text},
                        }
                    }
                else:
                    cmd = APP_CMD_SEND
                    msg_payload = {
                        "msg": {
                            "to_user_id": to_user_id,
                            "msgid": msgid,
                            "msgtype": "text",
                            "text": {"content": text},
                        }
                    }

                send_req_id = f"send-{uuid.uuid4().hex[:8]}"
                await ws.send_json({
                    "cmd": cmd,
                    "headers": {"req_id": send_req_id},
                    "body": msg_payload,
                })

                # Wait for send confirmation (quick timeout)
                try:
                    async with asyncio.timeout(10):
                        async for msg in ws:
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                payload = json.loads(msg.data)
                                if payload.get("cmd") == APP_CMD_PING:
                                    continue
                                if payload.get("headers", {}).get("req_id") == send_req_id:
                                    errcode = payload.get("errcode", 0)
                                    return errcode in (0, None)
                except asyncio.TimeoutError:
                    logger.warning("[WECOM] Send confirmation timeout — message may have gone through")
                    return True

                return True

        except Exception as exc:
            logger.error(f"WeCom delivery error: {exc}")
            return False


class Delivery:
    """Facade for delivery operations across all platforms.

    Creates the appropriate delivery service based on platform.
    """

    def __init__(self) -> None:
        """Initialize delivery with platform-specific services."""
        self._services: dict[str, DeliveryService] = {
            "feishu": FeishuDelivery(),
            "weixin": WeixinDelivery(),
            "wecom": WeComDelivery(),
            "console": ConsoleDelivery(),
        }

    def get_service(self, platform: str) -> DeliveryService:
        """Get the delivery service for a platform.

        Args:
            platform: Platform name.

        Returns:
            The DeliveryService for that platform.

        Raises:
            ValueError: If the platform is not supported for delivery.
        """
        if platform == "cli":
            # For CLI, we use console delivery
            platform = "console"
        if platform not in self._services:
            raise ValueError(f"Delivery not supported for platform: {platform}")
        return self._services[platform]

    async def deliver_response(
        self,
        platform: str,
        session_key: str,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """Send a formatted response to a session.

        Args:
            platform: Target platform.
            session_key: Session to reply in.
            text: Formatted response text.
            metadata: Optional platform-specific metadata.

        Returns:
            True if delivery succeeded.
        """
        service = self.get_service(platform)
        return await service.deliver(session_key, text, metadata)
