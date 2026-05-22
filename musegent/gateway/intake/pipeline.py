"""Intake Pipeline for MuseGent Gateway layer.

Orchestrates the intake flow after message normalization:
  1. Guardrails check (permission / rate limit / dedup)
  2. Link extraction from content
  3. Intent classification
  4. Routing to Core (capture) or recall based on intent
  5. Returns formatted delivery text

Per PROJECT_RULES §4.2, intake assembles CapturePacket and hands off to Core.
It does NOT handle storage.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from musegent.core.data import CaptureResult
from musegent.core.orchestrator import Orchestrator
from musegent.gateway.delivery import Delivery
from musegent.gateway.guardrails import Guardrails, GuardrailsResult
from musegent.gateway.intake.classifier import IntentClassifier
from musegent.gateway.intake.intents import IntentType
from musegent.gateway.normalizer import InboundMessage
from musegent.gateway.session import SessionManager
from musegent.storage.record_store import RecordStore

if TYPE_CHECKING:
    from musegent.storage.record_store import RecordStore


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# URL extraction
# ---------------------------------------------------------------------------

# Regex for detecting URLs in text
_URL_RE = re.compile(
    r"https?://"
    r"(?:[^/]+@)?"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+"
    r"[a-zA-Z]{2,}"
    r"(?:/[^\s]*)?",
    re.IGNORECASE,
)


def extract_link(content: str) -> str | None:
    """Extract the first URL from message content.

    Args:
        content: The message text.

    Returns:
        The URL if found, None otherwise.
    """
    match = _URL_RE.search(content)
    return match.group(0) if match else None


def strip_link(content: str, link: str) -> str:
    """Remove a URL from content (e.g. after extraction).

    Args:
        content: Original message text.
        link: The URL to remove.

    Returns:
        Content with the link removed.
    """
    return content.replace(link, "").strip()


# ---------------------------------------------------------------------------
# Intake result
# ---------------------------------------------------------------------------


@dataclass
class IntakeResult:
    """Result of the intake pipeline.

    Attributes:
        allowed: Whether the message passed guardrails.
        intent: Classified intent.
        reply_text: Formatted text to send back to user (if any).
        should_deliver: Whether delivery should be attempted.
        guardrails_reason: Reason if blocked by guardrails.
    """

    allowed: bool
    intent: IntentType
    reply_text: str | None = None
    should_deliver: bool = False
    guardrails_reason: str | None = None


# ---------------------------------------------------------------------------
# IntakePipeline
# ---------------------------------------------------------------------------


class IntakePipeline:
    """Orchestrates the full intake flow for a normalized inbound message.

    Order of operations:
      1. Guardrails: permission, rate limit, deduplication
      2. Link extraction (from content)
      3. Intent classification
      4. Route:
         - CAPTURE_RECORD → Core.orchestrator.capture()
         - RECALL_QUERY → RecordStore.search()
         - SEARCH_EXISTING → RecordStore.search()
         - UNSUPPORTED_COMMAND → friendly help text
      5. Format reply using delivery formatter
      6. Return (reply_text, should_deliver)

    Usage:
        pipeline = IntakePipeline(store=store)
        result = await pipeline.process(inbound_message)
        if result.should_deliver:
            await delivery.deliver_response(...)
    """

    def __init__(
        self,
        store: RecordStore,
        orchestrator: Orchestrator | None = None,
        classifier: IntentClassifier | None = None,
        guardrails: Guardrails | None = None,
        session_manager: SessionManager | None = None,
    ) -> None:
        """Initialize the intake pipeline.

        Args:
            store: RecordStore instance for persistence.
            orchestrator: Core orchestrator (creates one if None).
            classifier: IntentClassifier (creates one if None).
            guardrails: Guardrails instance (creates one if None).
            session_manager: SessionManager (creates one if None).
        """
        self._store = store
        self._orchestrator = orchestrator or Orchestrator()
        self._classifier = classifier or IntentClassifier()
        self._guardrails = guardrails or Guardrails()
        self._session = session_manager or SessionManager()

    async def process(self, message: InboundMessage) -> IntakeResult:
        """Process a normalized inbound message through the full intake pipeline.

        Args:
            message: Normalized inbound message.

        Returns:
            IntakeResult with the reply text and delivery flag.
        """
        logger.info(f"[INTAKE] Processing message from {message.session_key}: {message.content[:50]}")

        # 0. Normalize content — strip whitespace so guardrails dedup check
        # (which skips commands by checking startswith("/")) works correctly
        message.content = message.content.strip()

        # 1. Guardrails check
        guardrails_result = self._guardrails.check(message)
        if not guardrails_result.allowed:
            logger.info(f"[INTAKE] Blocked by guardrails: {guardrails_result.reason}")
            return IntakeResult(
                allowed=False,
                intent=IntentType.UNSUPPORTED_COMMAND,
                guardrails_reason=guardrails_result.reason,
                reply_text=guardrails_result.reason,
                should_deliver=True,
            )

        # 2. Group mention check (Feishu groups require @mention)
        if self._guardrails.is_group_mention_required(message):
            logger.info("[INTAKE] Group message without @mention — ignored")
            return IntakeResult(
                allowed=False,
                intent=IntentType.UNSUPPORTED_COMMAND,
                reply_text=None,
                should_deliver=False,
            )

        # 3. Update session
        self._session.touch(message.session_key, message.user_id)

        # 4. Link extraction
        link = extract_link(message.content)
        text = strip_link(message.content, link) if link else message.content.strip()

        # 5. Intent classification
        intent = self._classifier.classify(text or message.content)
        logger.info(f"[INTAKE] Intent: {intent.value}")

        # 6. Route based on intent
        if intent == IntentType.CAPTURE_RECORD:
            return await self._handle_capture(message, text, link)
        elif intent in (IntentType.RECALL_QUERY, IntentType.SEARCH_EXISTING):
            return await self._handle_recall(message, text)
        elif intent == IntentType.LIST_RECORDS:
            return self._handle_list(message)
        elif intent == IntentType.STATS:
            return self._handle_stats(message)
        elif intent == IntentType.HELP:
            return self._handle_help(message)
        else:
            return IntakeResult(
                allowed=True,
                intent=intent,
                reply_text=self._format_unsupported(text),
                should_deliver=True,
            )

    async def _handle_capture(
        self,
        message: InboundMessage,
        text: str,
        link: str | None,
    ) -> IntakeResult:
        """Handle a capture_record intent.

        Args:
            message: Original inbound message.
            text: Content (link removed).
            link: Extracted URL or None.

        Returns:
            IntakeResult with capture result reply.
        """
        if not text:
            return IntakeResult(
                allowed=True,
                intent=IntentType.CAPTURE_RECORD,
                reply_text="请输入要记录的内容。",
                should_deliver=True,
            )

        try:
            result: CaptureResult = await self._orchestrator.capture(text, link)
            record = self._store.add(
                content=text,
                link=link,
                source=message.platform,
                **result.to_record_fields(),
                status="confirmed",
            )
            if record is None:
                # Duplicate — find existing record and check if it needs re-analysis
                existing = self._store.search(text, limit=1)
                if existing:
                    rec = existing[0]
                    if rec.status in ("pending", "failed"):
                        # Re-run AI analysis for incomplete records
                        result = await self._orchestrator.capture(text, link)
                        rec = self._store.update(
                            rec.id,
                            **result.to_record_fields(),
                            status="confirmed",
                        )
                    if rec:
                        reply = self._format_capture(rec, result)
                    else:
                        reply = "✅ 这条内容已经记过了。"
                else:
                    reply = "✅ 这条内容已经记过了。"
            else:
                reply = self._format_capture(record, result)
            return IntakeResult(
                allowed=True,
                intent=IntentType.CAPTURE_RECORD,
                reply_text=reply,
                should_deliver=True,
            )

        except ValueError as exc:
            # LLM not configured
            logger.warning(f"[INTAKE] LLM not configured: {exc}")
            record = self._store.add(
                content=text,
                link=link,
                source=message.platform,
                status="pending",
            )
            if record is None:
                existing = self._store.search(text, limit=1)
                if existing:
                    reply = self._format_fallback(existing[0], str(exc))
                else:
                    reply = "✅ 这条内容已经记过了。"
            else:
                reply = self._format_fallback(record, str(exc))
            return IntakeResult(
                allowed=True,
                intent=IntentType.CAPTURE_RECORD,
                reply_text=reply,
                should_deliver=True,
            )

        except Exception as exc:
            logger.error(f"[INTAKE] Capture failed: {exc}")
            record = self._store.add(
                content=text,
                link=link,
                source=message.platform,
                status="failed",
            )
            if record is None:
                existing = self._store.search(text, limit=1)
                if existing:
                    reply = self._format_fallback(existing[0], str(exc))
                else:
                    reply = "✅ 这条内容已经记过了。"
            else:
                reply = self._format_fallback(record, str(exc))
            return IntakeResult(
                allowed=True,
                intent=IntentType.CAPTURE_RECORD,
                reply_text=reply,
                should_deliver=True,
            )

    async def _handle_recall(
        self,
        message: InboundMessage,
        query: str,
    ) -> IntakeResult:
        """Handle a recall_query or search_existing intent.

        Args:
            message: Original inbound message.
            query: Search query text.

        Returns:
            IntakeResult with recall results.
        """
        if not query:
            return IntakeResult(
                allowed=True,
                intent=IntentType.RECALL_QUERY,
                reply_text="请输入要搜索的关键词。\n用法：/recall <关键词>",
                should_deliver=True,
            )

        records = self._store.search(query, limit=20)

        if not records:
            reply = f"没有找到与「{query}」相关的记录。"
        else:
            lines = [f"🔍 找到 {len(records)} 条相关记录：\n"]
            for r in records[:5]:
                summary = r.summary or r.content[:40]
                lines.append(f"• [{r.id[:8]}] {summary}")
                why = r.why_saved or ""
                if why:
                    lines.append(f"  💡 {why}")
            reply = "\n".join(lines)

        return IntakeResult(
            allowed=True,
            intent=IntentType.RECALL_QUERY,
            reply_text=reply,
            should_deliver=True,
        )

    def _handle_list(self, message: InboundMessage) -> IntakeResult:
        """Handle list_records intent — show recent captures."""
        records = self._store.list_records(limit=10)
        if not records:
            reply = "还没有任何记录。直接发送内容即可开始记录。"
        else:
            lines = [f"📋 最近 {len(records)} 条记录：\n"]
            for r in records:
                summary = r.summary or r.content[:40]
                lines.append(f"• [{r.id[:8]}] {summary}")
        reply = "\n".join(lines)
        return IntakeResult(
            allowed=True,
            intent=IntentType.LIST_RECORDS,
            reply_text=reply,
            should_deliver=True,
        )

    def _handle_stats(self, message: InboundMessage) -> IntakeResult:
        """Handle stats intent — show capture statistics."""
        stats = self._store.stats()
        lines = [
            "📊 记录统计",
            "",
            f"总记录数：{stats.get('total', 0)}",
            f"今日新增：{stats.get('today', 0)}",
            f"本周新增：{stats.get('week', 0)}",
        ]
        if stats.get("by_source"):
            lines.append("")
            lines.append("按来源：")
            for src, cnt in stats["by_source"].items():
                lines.append(f"  {src}: {cnt}")
        return IntakeResult(
            allowed=True,
            intent=IntentType.STATS,
            reply_text="\n".join(lines),
            should_deliver=True,
        )

    def _handle_help(self, message: InboundMessage) -> IntakeResult:
        """Handle help intent — show available commands."""
        reply = (
            "🎯 MuseGent 命令：\n\n"
            "直接发送内容 → AI 解析并记录\n"
            "/add <内容> → 手动添加记录\n"
            "/recall <关键词> → 搜索已有记录\n"
            "/list → 查看最近记录\n"
            "/stats → 统计信息\n"
            "/help → 显示本帮助"
        )
        return IntakeResult(
            allowed=True,
            intent=IntentType.HELP,
            reply_text=reply,
            should_deliver=True,
        )

    # -------------------------------------------------------------------------
    # Formatting helpers
    # -------------------------------------------------------------------------

    def _format_capture(self, record: Any, result: CaptureResult) -> str:
        """Format a successful capture result as a reply.

        Per PROJECT_RULES §3.2, reply is 6 lines max with emoji labels.
        """
        lines = [
            "✅ 已记录",
            "",
            (record.summary if record else None) or (record.content[:50] if record else ""),
            "",
            f"💡 为什么记：{result.why_saved}",
        ]
        if result.context:
            lines.append(f"🔗 语境：{result.context}")
        if result.topics:
            lines.append(f"📎 关联：{', '.join(result.topics[:3])}")
        if result.actions:
            lines.append(f"🎯 下一步：{', '.join(result.actions[:2])}")
        return "\n".join(lines)

    def _format_fallback(self, record: Any, error: str | None = None) -> str:
        """Format a fallback reply when AI processing fails.

        Per PROJECT_RULES §7.1, the original text is saved and the user
        is told that AI analysis is temporarily unavailable.
        """
        lines = ["✅ 已记录原始内容"]
        if error and "not configured" in error.lower():
            lines.append("⚠️ AI 解析暂不可用，请先运行 `musegent connect` 配置模型。")
        else:
            lines.append("⚠️ AI 解析暂时失败，稍后将在后台重试。")
        return "\n".join(lines)

    def _format_unsupported(self, text: str) -> str:
        """Format a response for unsupported commands."""
        return (
            "暂不支持该命令。\n"
            "目前支持：直接发送内容记录，或使用 /recall <关键词> 搜索。\n"
            "输入 /help 查看所有命令。"
        )
