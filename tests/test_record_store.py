"""Tests for storage.record_store module."""


import pytest

from musegent.storage.record_store import (
    Record,
    RecordStatus,
    RecordStore,
    generate_record_id,
)


class TestGenerateRecordId:
    """Tests for generate_record_id function."""

    def test_same_content_same_id(self):
        """Same content should generate same ID."""
        id1 = generate_record_id("test content", None)
        id2 = generate_record_id("test content", None)
        assert id1 == id2

    def test_same_content_different_link_different_id(self):
        """Same content with different links should generate different IDs."""
        id1 = generate_record_id("test content", "https://example.com")
        id2 = generate_record_id("test content", "https://other.com")
        assert id1 != id2

    def test_different_content_different_id(self):
        """Different content should generate different IDs."""
        id1 = generate_record_id("content one", None)
        id2 = generate_record_id("content two", None)
        assert id1 != id2

    def test_id_length(self):
        """Generated ID should be 16 characters."""
        record_id = generate_record_id("test content", None)
        assert len(record_id) == 16

    def test_none_link_treated_as_empty(self):
        """None link and empty string should generate same ID."""
        id1 = generate_record_id("test", None)
        id2 = generate_record_id("test", "")
        assert id1 == id2


class TestRecord:
    """Tests for Record dataclass."""

    def test_record_creation(self):
        """Test basic record creation."""
        record = Record(
            id="test123",
            content="Test content",
            link="https://example.com",
            summary="Test summary",
            why_saved="testing",
            context="test context",
            topics=["topic1", "topic2"],
            actions=["action1"],
            confidence=0.85,
            status="confirmed",
            source="cli",
        )

        assert record.id == "test123"
        assert record.content == "Test content"
        assert record.link == "https://example.com"
        assert record.summary == "Test summary"
        assert record.why_saved == "testing"
        assert record.context == "test context"
        assert record.topics == ["topic1", "topic2"]
        assert record.actions == ["action1"]
        assert record.confidence == 0.85
        assert record.status == RecordStatus.CONFIRMED
        assert record.source == "cli"

    def test_record_to_dict(self):
        """Test record serialization to dictionary."""
        record = Record(
            id="test123",
            content="Test content",
            topics=["topic1", "topic2"],
            actions=["action1"],
        )

        data = record.to_dict()

        assert data["id"] == "test123"
        assert data["content"] == "Test content"
        assert data["topics"] == '["topic1", "topic2"]'
        assert data["actions"] == '["action1"]'

    def test_record_from_dict(self):
        """Test record deserialization from dictionary."""
        data = {
            "id": "test123",
            "content": "Test content",
            "link": "https://example.com",
            "summary": "Test summary",
            "why_saved": "testing",
            "context": "test context",
            "topics": '["topic1", "topic2"]',
            "actions": '["action1"]',
            "confidence": 0.85,
            "status": "confirmed",
            "source": "cli",
            "created_at": "2024-01-01T00:00:00",
            "updated_at": "2024-01-01T00:00:00",
        }

        record = Record.from_dict(data)

        assert record.id == "test123"
        assert record.content == "Test content"
        assert record.topics == ["topic1", "topic2"]
        assert record.actions == ["action1"]
        assert record.confidence == 0.85

    def test_record_default_values(self):
        """Test record default field values."""
        record = Record(id="test", content="content")

        assert record.link is None
        assert record.summary is None
        assert record.why_saved is None
        assert record.context is None
        assert record.topics == []
        assert record.actions == []
        assert record.confidence == 0.0
        assert record.status == RecordStatus.PENDING
        assert record.source == "cli"


class TestRecordStore:
    """Tests for RecordStore class."""

    @pytest.fixture
    def store(self, tmp_path, monkeypatch):
        """Create a RecordStore with temporary database."""
        # Set up temporary database path
        db_path = tmp_path / "test.db"
        monkeypatch.setattr("musegent.config.config.db_path", db_path)

        # Import and init database
        from musegent.storage.database import init_db
        init_db()

        return RecordStore()

    def test_add_record(self, store):
        """Test adding a new record."""
        record = store.add(
            content="Test content",
            link="https://example.com",
            summary="Test summary",
            why_saved="testing",
            confidence=0.9,
        )

        assert record is not None
        assert record.content == "Test content"
        assert record.link == "https://example.com"
        assert record.summary == "Test summary"
        assert record.why_saved == "testing"
        assert record.confidence == 0.9
        assert record.status == RecordStatus.PENDING

    def test_add_duplicate_returns_none(self, store):
        """Test that adding duplicate content returns None."""
        record1 = store.add(content="Unique content", link=None)
        record2 = store.add(content="Unique content", link=None)

        assert record1 is not None
        assert record2 is None

    def test_get_by_id(self, store):
        """Test retrieving a record by ID."""
        added = store.add(content="Test content")
        assert added is not None

        retrieved = store.get_by_id(added.id)

        assert retrieved is not None
        assert retrieved.id == added.id
        assert retrieved.content == "Test content"

    def test_get_by_id_not_found(self, store):
        """Test retrieving non-existent record returns None."""
        result = store.get_by_id("nonexistent")
        assert result is None

    def test_list_records(self, store):
        """Test listing records."""
        store.add(content="Content 1")
        store.add(content="Content 2")
        store.add(content="Content 3")

        records = store.list_records()

        assert len(records) == 3
        # Should be ordered by created_at DESC
        assert records[0].content == "Content 3"
        assert records[1].content == "Content 2"
        assert records[2].content == "Content 1"

    def test_list_records_with_limit(self, store):
        """Test listing records with limit."""
        for i in range(10):
            store.add(content=f"Content {i}")

        records = store.list_records(limit=5)

        assert len(records) == 5

    def test_list_records_with_offset(self, store):
        """Test listing records with offset."""
        for i in range(10):
            store.add(content=f"Content {i}")

        records = store.list_records(limit=5, offset=5)

        assert len(records) == 5

    def test_list_records_filter_by_status(self, store):
        """Test filtering records by status."""
        store.add(content="Pending content", status="pending")
        store.add(content="Confirmed content", status="confirmed")

        pending = store.list_records(status="pending")
        confirmed = store.list_records(status="confirmed")

        assert len(pending) == 1
        assert pending[0].content == "Pending content"
        assert len(confirmed) == 1
        assert confirmed[0].content == "Confirmed content"

    def test_list_records_filter_by_source(self, store):
        """Test filtering records by source."""
        store.add(content="CLI content", source="cli")
        store.add(content="Feishu content", source="feishu")

        cli_records = store.list_records(source="cli")
        feishu_records = store.list_records(source="feishu")

        assert len(cli_records) == 1
        assert cli_records[0].content == "CLI content"
        assert len(feishu_records) == 1
        assert feishu_records[0].content == "Feishu content"

    def test_list_today(self, store):
        """Test listing today's records."""
        store.add(content="Today content")

        records = store.list_today()

        assert len(records) == 1
        assert records[0].content == "Today content"

    def test_search(self, store):
        """Test searching records by keyword."""
        store.add(content="Python is great")
        store.add(content="JavaScript is popular")
        store.add(content="Rust is fast")

        results = store.search("Python")

        assert len(results) == 1
        assert results[0].content == "Python is great"

    def test_search_multiple_matches(self, store):
        """Test search with multiple matches."""
        store.add(content="Python tutorial")
        store.add(content="Python tips")
        store.add(content="JavaScript guide")

        results = store.search("Python")

        assert len(results) == 2

    def test_update(self, store):
        """Test updating a record."""
        added = store.add(content="Original content")
        assert added is not None

        updated = store.update(
            added.id,
            summary="Updated summary",
            why_saved="Updated intent",
            status="confirmed",
        )

        assert updated is not None
        assert updated.summary == "Updated summary"
        assert updated.why_saved == "Updated intent"
        assert updated.status == "confirmed"
        # Unchanged fields
        assert updated.content == "Original content"

    def test_update_not_found(self, store):
        """Test updating non-existent record returns None."""
        result = store.update("nonexistent", summary="New summary")
        assert result is None

    def test_count(self, store):
        """Test counting records."""
        assert store.count() == 0

        store.add(content="Content 1")
        store.add(content="Content 2")
        store.add(content="Content 3")

        assert store.count() == 3

    def test_count_with_status(self, store):
        """Test counting records with status filter."""
        store.add(content="Pending 1", status="pending")
        store.add(content="Pending 2", status="pending")
        store.add(content="Confirmed 1", status="confirmed")

        assert store.count() == 3
        assert store.count(status="pending") == 2
        assert store.count(status="confirmed") == 1

    def test_stats(self, store):
        """Test getting record statistics."""
        store.add(content="Pending 1", status="pending")
        store.add(content="Confirmed 1", status="confirmed")
        store.add(content="Today content", status="pending")

        stats = store.stats()

        assert stats["total"] == 3
        assert stats["pending"] == 2
        assert stats["confirmed"] == 1
        assert stats["failed"] == 0
        assert stats["today"] == 3
