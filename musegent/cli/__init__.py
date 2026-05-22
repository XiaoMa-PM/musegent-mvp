"""MuseGent CLI package."""

from musegent.cli.app import app


def main() -> None:
    """Console script entry point."""
    app()


__all__ = ["app", "main"]
