"""Tests for Phase 5 Gateway modules."""

import pytest
from datetime import datetime

from musegent.gateway.normalizer import MessageNormalizer, InboundMessage
from musegent.gateway.session import SessionManager, SessionContext
from musegent.gateway.guardrails import Guardrails, GuardrailsResult
from musegent.gateway.intake.pipeline import IntakePipeline, extract_link, strip_link
from musegent.gateway.intake.intents import IntentType
from musegent.gateway.adapters.feishu_adapter import FeishuAdapter, FeishuEventEnvelope


# ---------------------------------------------------------------------------
# Normalizer tests
# ---------------------------------------------------------------------------


class TestMessageNormalizer:
    def setup_method(self):
        self.n = MessageNormalizer()

    def test_normalize_feishu_dm(self):
        # Note: Feishu DM chat_id equals sender's open_id in reality
        payload = {
            "message_id": "msg_123",
            "chat_id": "ou_user1",  # In Feishu DMs, chat_id == sender's open_id
            "chat_type": "p2p",
            "sender": {"sender_id": {"open_id": "ou_user1"}},
            "content": '{"text": "hello MuseGent"}',
            "create_time": "1735689600",
            "mentions": [],
        }
        msg = self.n.normalize_feishu(payload)

        assert msg.message_id == "msg_123"
        assert msg.platform == "feishu"
        assert msg.content == "hello MuseGent"
        assert msg.user_id == "ou_user1"
        assert msg.chat_id == "ou_user1"
        assert msg.session_key == "feishu:dm:ou_user1"
        assert msg.mention is False

    def test_normalize_feishu_group_with_mention(self):
        payload = {
            "message_id": "msg_456",
            "chat_id": "oc_group1",
            "chat_type": "group",
            "sender": {"sender_id": {"open_id": "ou_user2"}},
            "content": '{"text": "@_user_1 hello"}',
            "create_time": "1735689600",
            "mentions": [{"key": "@_user_1", "id": {}}],
        }
        msg = self.n.normalize_feishu(payload)

        assert msg.session_key == "feishu:group:oc_group1:ou_user2"
        assert msg.mention is True

    def test_normalize_cli(self):
        payload = {
            "content": "test input",
            "user_id": "cli-user",
            "chat_id": "cli",
            "session_key": "cli:local",
        }
        msg = self.n.normalize_cli(payload)

        assert msg.platform == "cli"
        assert msg.content == "test input"
        assert msg.mention is True  # CLI always "mentioned"


# ---------------------------------------------------------------------------
# URL extraction tests
# ---------------------------------------------------------------------------


class TestLinkExtraction:
    def test_extract_link(self):
        assert extract_link("check this https://example.com/abc def") == "https://example.com/abc"
        assert extract_link("no link here") is None
        assert extract_link("https://foo.com/path?q=1") == "https://foo.com/path?q=1"

    def test_strip_link(self):
        text = "check this https://example.com/abc def"
        result = strip_link(text, "https://example.com/abc")
        assert "https://example.com/abc" not in result
        assert "check this" in result
        assert "def" in result


# ---------------------------------------------------------------------------
# Session tests
# ---------------------------------------------------------------------------


class TestSessionManager:
    def test_get_or_create(self):
        m = SessionManager()
        ctx = m.get_or_create("feishu:dm:chat1:user1", "user1")

        assert ctx.session_key == "feishu:dm:chat1:user1"
        assert ctx.user_id == "user1"
        assert ctx.message_count == 0

    def test_touch_increments_count(self):
        m = SessionManager()
        ctx = m.touch("feishu:dm:chat1:user1", "user1")
        assert ctx.message_count == 1

        ctx = m.touch("feishu:dm:chat1:user1", "user1")
        assert ctx.message_count == 2

    def test_rate_limit(self):
        m = SessionManager()
        key = "feishu:dm:chat1:user1"
        user = "user1"

        for i in range(20):
            result = m.is_rate_limited(key, user, max_per_window=20)
            assert result is False
            m.touch(key, user)

        # 21st message should be rate limited
        result = m.is_rate_limited(key, user, max_per_window=20)
        assert result is True

    def test_metadata(self):
        m = SessionManager()
        m.set_metadata("feishu:dm:chat1:user1", "user1", "pending_record", "abc123")
        val = m.get_metadata("feishu:dm:chat1:user1", "user1", "pending_record")
        assert val == "abc123"

    def test_build_session_key_dm(self):
        key = SessionManager.build_session_key("feishu", "oc_abc", "ou_user1", "p2p")
        assert key == "feishu:dm:oc_abc:ou_user1"

    def test_build_session_key_group(self):
        key = SessionManager.build_session_key("feishu", "oc_group", "ou_user1", "group")
        assert key == "feishu:group:oc_group:ou_user1"


# ---------------------------------------------------------------------------
# Guardrails tests
# ---------------------------------------------------------------------------


class TestGuardrails:
    def setup_method(self):
        self.g = Guardrails(dedup_window=300, rate_limit_per_window=20)

    def _make_msg(self, platform="feishu", session_key="feishu:dm:chat1:user1", content="hello", message_id=None):
        return InboundMessage(
            message_id=message_id or "msg_1",
            platform=platform,
            session_key=session_key,
            user_id="user1",
            chat_id="chat1",
            content=content,
            timestamp=datetime.now(),
        )

    def test_feishu_dm_allowed(self):
        msg = self._make_msg("feishu", "feishu:dm:chat1:user1")
        result = self.g.check(msg)
        assert result.allowed is True

    def test_weixin_group_blocked(self):
        msg = self._make_msg("weixin", "weixin:group:chat1:user1")
        result = self.g.check(msg)
        assert result.allowed is False
        assert "not yet supported" in result.reason

    def test_dedup_same_message(self):
        # Same message_id (Feishu redelivery) within window → deduped
        msg = self._make_msg("feishu", "feishu:dm:chat1:user1", "hello", message_id="msg_1")
        result1 = self.g.check(msg)
        assert result1.allowed is True

        # Same message_id again → blocked
        msg2 = self._make_msg("feishu", "feishu:dm:chat1:user1", "hello", message_id="msg_1")
        result2 = self.g.check(msg2)
        assert result2.allowed is False

    def test_different_content_not_deduped(self):
        msg1 = self._make_msg("feishu", "feishu:dm:chat1:user1", "hello", message_id="msg_1")
        msg2 = self._make_msg("feishu", "feishu:dm:chat1:user1", "world", message_id="msg_2")
        r1 = self.g.check(msg1)
        r2 = self.g.check(msg2)
        assert r1.allowed is True
        assert r2.allowed is True

    def test_command_never_deduped(self):
        """Commands (starting with /) are never deduped — repeatable actions."""
        msg1 = self._make_msg("feishu", "feishu:dm:chat1:user1", "/help", message_id="msg_1")
        msg2 = self._make_msg("feishu", "feishu:dm:chat1:user1", "/help", message_id="msg_2")
        msg3 = self._make_msg("feishu", "feishu:dm:chat1:user1", "/list", message_id="msg_3")
        r1 = self.g.check(msg1)
        r2 = self.g.check(msg2)
        r3 = self.g.check(msg3)
        assert r1.allowed is True
        assert r2.allowed is True
        assert r3.allowed is True

    def test_is_group_mention_required_feishu(self):
        msg = InboundMessage(
            message_id="msg_1",
            platform="feishu",
            session_key="feishu:group:chat1:user1",
            user_id="user1",
            chat_id="chat1",
            content="hello",
            mention=False,
        )
        assert self.g.is_group_mention_required(msg) is True

        msg.mention = True
        assert self.g.is_group_mention_required(msg) is False

    def test_rate_limit_per_session(self):
        key = "feishu:dm:chat1:user1"
        user = "user1"

        # Exhaust rate limit (limit is 20 per setup_method)
        for i in range(20):
            self.g._check_rate_limit(InboundMessage(
                message_id=f"msg_{i}",
                platform="feishu",
                session_key=key,
                user_id=user,
                chat_id="chat1",
                content=f"msg {i}",
            ))

        msg = self._make_msg("feishu", key)
        result = self.g._check_rate_limit(msg)
        assert result.allowed is False


# ---------------------------------------------------------------------------
# Feishu adapter tests
# ---------------------------------------------------------------------------


class TestFeishuAdapter:
    async def _handler(self, msg: InboundMessage):
        return {"processed": True, "content": msg.content}

    def test_parse_event_envelope(self):
        payload = {
            "schema": 2,
            "header": {
                "event_type": "im.message.receive_v1",
                "event_time": "1735689600",
                "event_nonce": "nonce123",
            },
            "event": {
                "message": {
                    "message_id": "msg_abc",
                    "chat_id": "oc_chat",
                    "chat_type": "p2p",
                    "content": '{"text": "hello"}',
                    "create_time": "1735689600",
                    "mentions": [],
                },
                "sender": {
                    "sender_id": {"open_id": "ou_user"},
                },
            },
        }
        envelope = FeishuEventEnvelope(**payload)
        assert envelope.schema_version == 2
        assert envelope.header["event_type"] == "im.message.receive_v1"

    @pytest.mark.asyncio
    async def test_adapter_url_verification_challenge(self):
        adapter = FeishuAdapter(message_handler=self._handler)
        payload = {"challenge": "test_challenge_token_123"}
        result = await adapter.handle_raw_payload(payload)
        assert result["challenge"] == "test_challenge_token_123"

    @pytest.mark.asyncio
    async def test_adapter_processes_message_event(self):
        adapter = FeishuAdapter(message_handler=self._handler)
        payload = {
            "header": {
                "event_type": "im.message.receive_v1",
                "event_time": "1735689600",
                "event_nonce": "nonce123",
            },
            "event": {
                "message": {
                    "message_id": "msg_abc",
                    "chat_id": "oc_chat",
                    "chat_type": "p2p",
                    "content": '{"text": "hello MuseGent"}',
                    "create_time": "1735689600",
                    "mentions": [],
                },
                "sender": {
                    "sender_id": {"open_id": "ou_user"},
                },
            },
        }
        result = await adapter.handle_raw_payload(payload)
        assert result["code"] == 0

    @pytest.mark.asyncio
    async def test_adapter_ignores_other_event_types(self):
        adapter = FeishuAdapter(message_handler=self._handler)
        payload = {
            "header": {
                "event_type": "im.message.update_v1",
                "event_time": "1735689600",
                "event_nonce": "nonce123",
            },
            "event": {},
        }
        result = await adapter.handle_raw_payload(payload)
        assert result["code"] == 0
