"""MuseGent SQLite Database Operations."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Generator

from musegent.config import config


@contextmanager
def get_connection() -> Generator[sqlite3.Connection, None, None]:
    """Get a database connection with row factory.

    Yields:
        sqlite3.Connection: Database connection with dict-like row access.
    """
    config.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.db_path))
    conn.row_factory = sqlite3.Row
    # Mapped/network workspaces can fail to create SQLite journal files reliably.
    conn.execute("PRAGMA journal_mode=MEMORY")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Initialize the database with required tables."""
    with get_connection() as conn:
        cursor = conn.cursor()

        # Records table - main storage for captured content
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS records (
                id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                link TEXT,
                summary TEXT,
                why_saved TEXT,
                context TEXT,
                topics TEXT,
                actions TEXT,
                confidence REAL DEFAULT 0.0,
                status TEXT DEFAULT 'pending',
                source TEXT DEFAULT 'cli',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # Sessions table - for conversation context
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                channel TEXT NOT NULL,
                user_id TEXT,
                created_at TEXT NOT NULL,
                last_activity_at TEXT NOT NULL
            )
        """)

        # Indexes for common queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_records_hash
            ON records(id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_records_created_at
            ON records(created_at)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_records_status
            ON records(status)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sessions_last_activity
            ON sessions(last_activity_at)
        """)

        conn.commit()


def execute_query(
    query: str,
    params: tuple = (),
    fetch: str = "all",
) -> list[sqlite3.Row] | sqlite3.Row | None:
    """Execute a query and return results.

    Args:
        query: SQL query string.
        params: Query parameters.
        fetch: "one", "all", or "none".

    Returns:
        Query results based on fetch mode.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)

        if fetch == "one":
            return cursor.fetchone()
        elif fetch == "all":
            return cursor.fetchall()
        else:
            return None


def execute_write(query: str, params: tuple = ()) -> sqlite3.Cursor:
    """Execute a write query and return the cursor.

    Args:
        query: SQL query string.
        params: Query parameters.

    Returns:
        Cursor after execution.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        conn.commit()
        return cursor


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert a sqlite3.Row to a dictionary.

    Args:
        row: SQLite row object.

    Returns:
        Dictionary representation or None.
    """
    if row is None:
        return None
    return dict(zip(row.keys(), row))


def timestamp_now() -> str:
    """Get current timestamp in ISO format.

    Returns:
        ISO format timestamp string.
    """
    return datetime.now().isoformat()
