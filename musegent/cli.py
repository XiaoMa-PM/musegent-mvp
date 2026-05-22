"""Compatibility wrapper for the packaged MuseGent CLI."""

from musegent.cli import app


def main() -> None:
    """Run the packaged CLI."""
    app()


if __name__ == "__main__":
    main()
