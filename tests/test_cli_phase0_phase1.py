"""Integration tests for Phase 0 and Phase 1 CLI behavior."""

from pathlib import Path

from typer.testing import CliRunner

from musegent.cli import app
from musegent.config import Config
from musegent.storage.database import execute_query
from musegent.storage.init import init_database

runner = CliRunner()


def test_config_reads_documented_env_names(monkeypatch):
    """Config should read the env vars documented in .env.example."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("MUSEGENT_DB_PATH", "data/test-doc-path.db")
    monkeypatch.setenv("MUSEGENT_LOG_LEVEL", "DEBUG")

    config = Config()

    assert config.anthropic_api_key == "test-key"
    assert config.db_path == Path("data/test-doc-path.db")
    assert config.log_level == "DEBUG"


def test_init_database_uses_canonical_schema(tmp_path, monkeypatch):
    """The init script should create the same schema used at runtime."""
    db_path = tmp_path / "init.db"
    monkeypatch.setattr("musegent.config.config.db_path", db_path)

    init_database()

    columns = execute_query("PRAGMA table_info(records)", fetch="all")
    column_names = {column["name"] for column in columns}

    assert "status" in column_names
    assert "hash" not in column_names


def test_cli_add_list_and_stats(tmp_path, monkeypatch):
    """CLI commands should persist and display stored records."""
    db_path = tmp_path / "cli.db"
    monkeypatch.setattr("musegent.config.config.db_path", db_path)

    add_result = runner.invoke(app, ["add", "Phase test record"])
    assert add_result.exit_code == 0
    assert "Recorded" in add_result.stdout

    list_result = runner.invoke(app, ["list"])
    assert list_result.exit_code == 0
    assert "Phase test record" in list_result.stdout

    stats_result = runner.invoke(app, ["stats"])
    assert stats_result.exit_code == 0
    assert "Total records: 1" in stats_result.stdout


def test_cli_list_today_filters_current_records(tmp_path, monkeypatch):
    """Today's list should include records created today."""
    db_path = tmp_path / "today.db"
    monkeypatch.setattr("musegent.config.config.db_path", db_path)

    runner.invoke(app, ["add", "Today's record"])
    result = runner.invoke(app, ["list", "--today"])

    assert result.exit_code == 0
    assert "Today's record" in result.stdout
