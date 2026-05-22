"""Tests for Weixin and WeCom gateway adapters."""

import pytest

from musegent.gateway.normalizer import MessageNormalizer, InboundMessage


class TestWeixinNormalizer:
    """Test Weixin message normalization."""

    def test_normalize_weixin_dm(self):
        """Test normalizing a Weixin DM message."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wx-msg-123",
            "wxid": "user-abc",
            "to_wxid": "bot-id",
            "content": "Hello bot",
            "create_time": 1713000000,
        }
        msg = normalizer.normalize_weixin(payload)

        assert msg.message_id == "wx-msg-123"
        assert msg.platform == "weixin"
        assert msg.user_id == "user-abc"
        assert msg.chat_id == "bot-id"
        assert msg.content == "Hello bot"
        assert msg.session_key == "weixin:dm:bot-id:user-abc"
        assert msg.mention is False

    def test_normalize_weixin_with_json_content(self):
        """Test normalizing Weixin message with JSON content wrapper."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wx-msg-456",
            "wxid": "user-xyz",
            "to_wxid": "bot-id",
            "content": '{"text": "Test message"}',
            "create_time": 1713000000,
        }
        msg = normalizer.normalize_weixin(payload)

        assert msg.content == "Test message"

    def test_normalize_weixin_empty_content_skipped(self):
        """Test that empty content produces empty text."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wx-msg-789",
            "wxid": "user-abc",
            "to_wxid": "bot-id",
            "content": "",
            "create_time": 1713000000,
        }
        msg = normalizer.normalize_weixin(payload)

        assert msg.content == ""


class TestWeComNormalizer:
    """Test WeCom message normalization."""

    def test_normalize_wecom_dm(self):
        """Test normalizing a WeCom DM message."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wecom-msg-123",
            "wxid": "worker-001",
            "to_wxid": "bot-001",
            "content": "Hello from enterprise",
            "create_time": 1713000000,
            "is_group": False,
        }
        msg = normalizer.normalize_wecom(payload)

        assert msg.message_id == "wecom-msg-123"
        assert msg.platform == "wecom"
        assert msg.user_id == "worker-001"
        assert msg.chat_id == "bot-001"
        assert msg.content == "Hello from enterprise"
        assert msg.session_key == "wecom:dm:bot-001:worker-001"

    def test_normalize_wecom_group(self):
        """Test normalizing a WeCom group message."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wecom-msg-456",
            "wxid": "member-001",
            "to_wxid": "group-001",
            "content": "Hello group",
            "create_time": 1713000000,
            "is_group": True,
        }
        msg = normalizer.normalize_wecom(payload)

        assert msg.session_key == "wecom:group:group-001:member-001"

    def test_normalize_wecom_with_reply_text(self):
        """Test WeCom message with reply_text in content."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wecom-msg-789",
            "wxid": "worker-001",
            "to_wxid": "bot-001",
            "content": "Reply to question",
            "create_time": 1713000000,
            "is_group": False,
            "reply_text": "Original question",
        }
        msg = normalizer.normalize_wecom(payload)

        assert msg.content == "Reply to question"
        assert msg.raw.get("reply_text") == "Original question"


class TestNormalizeGeneric:
    """Test the generic normalize() method."""

    def test_normalize_feishu_via_generic(self):
        """Test feishu normalization via generic method."""
        normalizer = MessageNormalizer()
        payload = {
            "message_id": "fs-msg-1",
            "chat_id": "chat-abc",
            "chat_type": "p2p",
            "sender": {"sender_id": {"open_id": "user-xyz"}},
            "content": '{"text": "Feishu message"}',
            "create_time": "1713000000000",
            "mentions": [],
        }
        msg = normalizer.normalize("feishu", payload)

        assert msg.platform == "feishu"
        assert msg.content == "Feishu message"

    def test_normalize_weixin_via_generic(self):
        """Test weixin normalization via generic method."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wx-msg-1",
            "wxid": "user-abc",
            "to_wxid": "bot-id",
            "content": "Weixin test",
            "create_time": 1713000000,
        }
        msg = normalizer.normalize("weixin", payload)

        assert msg.platform == "weixin"
        assert msg.content == "Weixin test"

    def test_normalize_wecom_via_generic(self):
        """Test wecom normalization via generic method."""
        normalizer = MessageNormalizer()
        payload = {
            "msg_id": "wecom-msg-1",
            "wxid": "worker-001",
            "to_wxid": "bot-001",
            "content": "WeCom test",
            "create_time": 1713000000,
            "is_group": False,
        }
        msg = normalizer.normalize("wecom", payload)

        assert msg.platform == "wecom"
        assert msg.content == "WeCom test"

    def test_normalize_unsupported_platform_raises(self):
        """Test that unsupported platform raises ValueError."""
        normalizer = MessageNormalizer()
        with pytest.raises(ValueError, match="Unsupported platform"):
            normalizer.normalize("telegram", {})


class TestWeixinAdapterImports:
    """Test that Weixin adapter can be imported and basic structure."""

    def test_weixin_adapter_imports(self):
        """Test weixin_adapter module imports without error."""
        from musegent.gateway.adapters.weixin_adapter import (
            WeixinAdapter,
            ILINK_BASE_URL,
            ITEM_TEXT,
            MSG_TYPE_BOT,
            _headers,
            _json_dumps,
        )
        assert ILINK_BASE_URL == "https://ilinkai.weixin.qq.com"
        assert ITEM_TEXT == 1
        assert MSG_TYPE_BOT == 2

    def test_weixin_adapter_instantiable(self):
        """Test weixin_adapter can be instantiated with no-op handler."""
        from musegent.gateway.adapters.weixin_adapter import WeixinAdapter

        async def noop(msg: InboundMessage):
            pass

        adapter = WeixinAdapter(message_handler=noop)
        # Config fields are used as fallbacks, so account_id may be populated from .env
        assert adapter is not None
        assert adapter._handler is not None
        assert adapter._normalizer is not None


class TestWeComAdapterImports:
    """Test that WeCom adapter can be imported and basic structure."""

    def test_wecom_adapter_imports(self):
        """Test wecom_adapter module imports without error."""
        from musegent.gateway.adapters.wecom_adapter import (
            WeComAdapter,
            DEFAULT_WS_URL,
            APP_CMD_SEND,
            check_wecom_requirements,
        )
        assert DEFAULT_WS_URL == "wss://openws.work.weixin.qq.com"
        assert APP_CMD_SEND == "aibot_send_msg"

    def test_wecom_adapter_instantiable(self):
        """Test wecom_adapter can be instantiated with no-op handler."""
        from musegent.gateway.adapters.wecom_adapter import WeComAdapter

        async def noop(msg: InboundMessage):
            pass

        adapter = WeComAdapter(message_handler=noop)
        assert adapter._bot_id == ""
        assert adapter._secret == ""


class TestDeliveryServices:
    """Test delivery service registration."""

    def test_weixin_delivery_registered(self):
        """Test WeixinDelivery is registered in Delivery."""
        from musegent.gateway.delivery import Delivery

        delivery = Delivery()
        service = delivery.get_service("weixin")
        assert service is not None
        assert service.__class__.__name__ == "WeixinDelivery"

    def test_wecom_delivery_registered(self):
        """Test WeComDelivery is registered in Delivery."""
        from musegent.gateway.delivery import Delivery

        delivery = Delivery()
        service = delivery.get_service("wecom")
        assert service is not None
        assert service.__class__.__name__ == "WeComDelivery"

    def test_feishu_delivery_still_present(self):
        """Test FeishuDelivery is still available."""
        from musegent.gateway.delivery import Delivery, FeishuDelivery

        delivery = Delivery()
        service = delivery.get_service("feishu")
        assert isinstance(service, FeishuDelivery)


class TestConfigWeComFields:
    """Test that WeCom config fields are present."""

    def test_wecom_config_fields(self):
        """Test WeCom config fields exist and are optional."""
        from musegent.config import config

        assert hasattr(config, "wecom_bot_id")
        assert hasattr(config, "wecom_bot_secret")
        assert hasattr(config, "wecom_app_id")
        assert hasattr(config, "wecom_app_secret")
        assert hasattr(config, "wecom_websocket_url")

    def test_weixin_config_fields(self):
        """Test Weixin config fields exist and are optional."""
        from musegent.config import config

        assert hasattr(config, "weixin_app_id")
        assert hasattr(config, "weixin_app_secret")