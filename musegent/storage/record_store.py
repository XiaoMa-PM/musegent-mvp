"""MuseGent Record Store - Core storage operations for capture records."""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any


class RecordStatus(str, Enum):
    """Possible status values for a capture record."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"

from musegent.config import config
from musegent.storage.database import (
    execute_query,
    execute_write,
    row_to_dict,
    timestamp_now,
)


@dataclass
class Record:
    """Represents a captured record."""

    id: str
    content: str
    link: str | None = None
    summary: str | None = None
    why_saved: str | None = None
    context: str | None = None
    topics: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    confidence: float = 0.0
    status: RecordStatus = field(default_factory=lambda: RecordStatus.PENDING)
    source: str = "cli"
    created_at: str = field(default_factory=timestamp_now)
    updated_at: str = field(default_factory=timestamp_now)

    def to_dict(self) -> dict[str, Any]:
        """Convert record to dictionary.

        Returns:
            Dictionary representation of the record.
        """
        data = asdict(self)
        # Serialize lists to JSON strings; status is already str (str, Enum)
        data["topics"] = json.dumps(self.topics)
        data["actions"] = json.dumps(self.actions)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Record":
        """Create a Record from a dictionary.

        Args:
            data: Dictionary with record fields.

        Returns:
            Record instance.
        """
        # Deserialize JSON strings back to lists
        topics = data.get("topics", "[]")
        actions = data.get("actions", "[]")

        if isinstance(topics, str):
            topics = json.loads(topics)
        if isinstance(actions, str):
            actions = json.loads(actions)

        # Normalize status — DB stores plain strings; convert to enum
        status_val = data.get("status", "pending")
        if isinstance(status_val, str):
            try:
                status_val = RecordStatus(status_val)
            except ValueError:
                status_val = RecordStatus.PENDING

        return cls(
            id=data["id"],
            content=data["content"],
            link=data.get("link"),
            summary=data.get("summary"),
            why_saved=data.get("why_saved"),
            context=data.get("context"),
            topics=topics or [],
            actions=actions or [],
            confidence=data.get("confidence", 0.0),
            status=status_val,
            source=data.get("source", "cli"),
            created_at=data.get("created_at", timestamp_now()),
            updated_at=data.get("updated_at", timestamp_now()),
        )


def generate_record_id(content: str, link: str | None = None) -> str:
    """Generate a unique record ID from content and link.

    Args:
        content: Original text content.
        link: Optional URL link.

    Returns:
        SHA256 hash truncated to 16 characters.
    """
    content_to_hash = f"{content}|{link or ''}"
    return hashlib.sha256(content_to_hash.encode()).hexdigest()[:16]


class RecordStore:
    """Store for managing capture records."""

    def __init__(self) -> None:
        """Initialize the record store."""
        self.dedup_window = config.dedup_window  # seconds

    def add(
        self,
        content: str,
        link: str | None = None,
        summary: str | None = None,
        why_saved: str | None = None,
        context: str | None = None,
        topics: list[str] | None = None,
        actions: list[str] | None = None,
        confidence: float = 0.0,
        status: RecordStatus | str = RecordStatus.PENDING,
        source: str = "cli",
    ) -> Record | None:
        """Add a new record or return existing if duplicate.

        Args:
            content: Original text content.
            link: Optional URL link.
            summary: AI-generated summary.
            why_saved: User's intent for saving.
            context: Context hypothesis.
            topics: Related topics.
            actions: Action suggestions.
            confidence: AI confidence score.
            status: Record status.
            source: Source platform.

        Returns:
            Record if added, None if duplicate.
        """
        record_id = generate_record_id(content, link)

        # Check for exact duplicate
        existing = self.get_by_id(record_id)
        if existing:
            return None

        # Check for recent duplicate within dedup window
        recent = self._check_dedup_window(content, link)
        if recent:
            return None

        # Normalize status to enum (accept str for backward compatibility)
        if isinstance(status, str):
            try:
                status = RecordStatus(status)
            except ValueError:
                status = RecordStatus.PENDING

        # Create new record
        now = timestamp_now()
        record = Record(
            id=record_id,
            content=content,
            link=link,
            summary=summary,
            why_saved=why_saved,
            context=context,
            topics=topics or [],
            actions=actions or [],
            confidence=confidence,
            status=status,
            source=source,
            created_at=now,
            updated_at=now,
        )

        # Insert into database
        data = record.to_dict()
        execute_write(
            """
            INSERT INTO records (
                id, content, link, summary, why_saved, context,
                topics, actions, confidence, status, source,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["id"],
                data["content"],
                data["link"],
                data["summary"],
                data["why_saved"],
                data["context"],
                data["topics"],
                data["actions"],
                data["confidence"],
                data["status"],
                data["source"],
                data["created_at"],
                data["updated_at"],
            ),
        )

        return record

    def _check_dedup_window(self, content: str, link: str | None = None) -> bool:
        """Check if a similar record was added within the dedup window.

        Args:
            content: Content to check.
            link: Optional link to check.

        Returns:
            True if duplicate found within window.
        """
        cutoff = datetime.now() - timedelta(seconds=self.dedup_window)
        cutoff_str = cutoff.isoformat()

        row = execute_query(
            """
            SELECT id FROM records
            WHERE content = ? AND link IS ? AND created_at > ?
            LIMIT 1
            """,
            (content, link, cutoff_str),
            fetch="one",
        )

        return row is not None

    def get_by_id(self, record_id: str) -> Record | None:
        """Get a record by its ID.

        Args:
            record_id: Record ID (hash).

        Returns:
            Record if found, None otherwise.
        """
        row = execute_query(
            "SELECT * FROM records WHERE id = ?",
            (record_id,),
            fetch="one",
        )

        if row is None:
            return None

        return Record.from_dict(row_to_dict(row))

    def list_records(
        self,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        source: str | None = None,
    ) -> list[Record]:
        """List records with optional filters.

        Args:
            limit: Maximum number of records to return.
            offset: Number of records to skip.
            status: Filter by status.
            source: Filter by source.

        Returns:
            List of records.
        """
        query = "SELECT * FROM records"
        params: list[Any] = []

        conditions = []
        if status:
            conditions.append("status = ?")
            params.append(status)
        if source:
            conditions.append("source = ?")
            params.append(source)

        if conditions:
            query += " WHERE " + " AND ".join(conditions)

        query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = execute_query(query, tuple(params), fetch="all")

        return [Record.from_dict(row_to_dict(row)) for row in rows]

    def list_today(self) -> list[Record]:
        """List records created today.

        Returns:
            List of today's records.
        """
        today = datetime.now().date().isoformat()
        rows = execute_query(
            """
            SELECT * FROM records
            WHERE date(created_at) = ?
            ORDER BY created_at DESC
            """,
            (today,),
            fetch="all",
        )

        return [Record.from_dict(row_to_dict(row)) for row in rows]

    def search(self, keyword: str, limit: int = 20) -> list[Record]:
        """Search records by keyword in content or summary.

        Args:
            keyword: Search keyword.
            limit: Maximum number of results.

        Returns:
            List of matching records.
        """
        # Escape SQL LIKE wildcards so literal % or _ in the keyword don't match anything
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        rows = execute_query(
            """
            SELECT * FROM records
            WHERE content LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\' OR why_saved LIKE ? ESCAPE '\\'
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (pattern, pattern, pattern, limit),
            fetch="all",
        )

        return [Record.from_dict(row_to_dict(row)) for row in rows]

    def update(
        self,
        record_id: str,
        summary: str | None = None,
        why_saved: str | None = None,
        context: str | None = None,
        topics: list[str] | None = None,
        actions: list[str] | None = None,
        confidence: float | None = None,
        status: RecordStatus | str | None = None,
    ) -> Record | None:
        """Update an existing record.

        Args:
            record_id: ID of record to update.
            summary: New summary.
            why_saved: New intent.
            context: New context.
            topics: New topics.
            actions: New actions.
            confidence: New confidence.
            status: New status.

        Returns:
            Updated record or None if not found.
        """
        existing = self.get_by_id(record_id)
        if existing is None:
            return None

        updates: list[str] = []
        params: list[Any] = []

        if summary is not None:
            updates.append("summary = ?")
            params.append(summary)
        if why_saved is not None:
            updates.append("why_saved = ?")
            params.append(why_saved)
        if context is not None:
            updates.append("context = ?")
            params.append(context)
        if topics is not None:
            updates.append("topics = ?")
            params.append(json.dumps(topics))
        if actions is not None:
            updates.append("actions = ?")
            params.append(json.dumps(actions))
        if confidence is not None:
            updates.append("confidence = ?")
            params.append(confidence)
        if status is not None:
            updates.append("status = ?")
            params.append(status)

        if not updates:
            return existing

        updates.append("updated_at = ?")
        params.append(timestamp_now())
        params.append(record_id)

        query = f"UPDATE records SET {', '.join(updates)} WHERE id = ?"
        execute_write(query, tuple(params))

        return self.get_by_id(record_id)

    def count(self, status: str | None = None) -> int:
        """Count total records.

        Args:
            status: Optional status filter.

        Returns:
            Total record count.
        """
        if status:
            row = execute_query(
                "SELECT COUNT(*) as count FROM records WHERE status = ?",
                (status,),
                fetch="one",
            )
        else:
            row = execute_query(
                "SELECT COUNT(*) as count FROM records",
                fetch="one",
            )

        return row["count"] if row else 0

    def stats(self) -> dict[str, Any]:
        """Get statistics about records.

        Returns:
            Dictionary with record statistics.
        """
        # Single query for status counts via GROUP BY
        rows = execute_query(
            "SELECT status, COUNT(*) as cnt FROM records GROUP BY status",
            fetch="all",
        )
        counts: dict[str, int] = {"pending": 0, "confirmed": 0, "failed": 0}
        for row in rows:
            counts[row["status"]] = row["cnt"]

        today_count = len(self.list_today())

        return {
            "total": sum(counts.values()),
            "pending": counts["pending"],
            "confirmed": counts["confirmed"],
            "failed": counts["failed"],
            "today": today_count,
        }
