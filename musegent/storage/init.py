"""MuseGent Storage Initialization Module."""

from musegent.config import config
from musegent.storage.database import init_db


def init_database() -> None:
    """Initialize the database using the canonical schema."""
    init_db()


def main() -> None:
    """Entry point for database initialization."""
    print(f"Initializing database at: {config.db_path}")
    init_database()
    print("Database initialized successfully.")


if __name__ == "__main__":
    main()
