"""MuseGent CLI application and shared command helpers."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import dataclass
from typing import Iterable

import typer
from rich.console import Console
from rich.table import Table

from musegent.cli.llm_setup import print_llm_config, run_connect_wizard
from musegent.config import config
from musegent.core.orchestrator import Orchestrator
from musegent.llm.healthcheck import HealthcheckReport, LLMHealthcheck
from musegent.llm.settings import LLMSettingsStore
from musegent.storage.database import init_db
from musegent.storage.record_store import Record, RecordStore

console = Console()
app = typer.Typer(
    name="musegent",
    help="MuseGent - 你的认知流管理系统",
    add_completion=False,
)

# Module-level cached orchestrator — initialized once, reused across all CLI captures.
_orchestrator: Orchestrator | None = None


def _get_orchestrator() -> Orchestrator | None:
    """Return the cached orchestrator, building it on first call.

    Returns None if LLM is not configured (run ``musegent connect`` first).
    The returned orchestrator is reused for all subsequent captures.
    """
    global _orchestrator  # noqa: PLW0603
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator


@dataclass
class CaptureResult:
    """Outcome of a CLI capture request."""

    record: Record | None
    duplicate: bool = False
    ai_used: bool = False
    ai_error: str | None = None


def ensure_store() -> RecordStore:
    """Initialize storage on demand and return a record store."""
    try:
        init_db()
    except sqlite3.OperationalError as exc:
        console.print(
            "[red]Storage initialization failed.[/red] "
            f"Database path: {config.db_path}. "
            "If you are on a mapped/network drive, set `MUSEGENT_DB_PATH` to another writable path."
        )
        raise typer.Exit(code=1) from exc
    return RecordStore()


def capture_record(
    store: RecordStore,
    *,
    text: str,
    link: str | None = None,
    source: str = "cli",
) -> CaptureResult:
    """Capture a record with AI enrichment when available."""
    orchestrator = _get_orchestrator()
    if orchestrator is None:
        record = store.add(content=text, link=link, source=source, status="pending")
        return CaptureResult(
            record=record,
            duplicate=record is None,
            ai_error="LLM not configured. Run `musegent connect` first.",
        )

    try:
        analysis = asyncio.run(orchestrator.capture(text, link))
        record = store.add(
            content=text,
            link=link,
            source=source,
            **analysis.to_record_fields(),
            status="confirmed",
        )
        return CaptureResult(record=record, duplicate=record is None, ai_used=True)
    except ValueError as exc:
        # LLM not configured (from_config raised ValueError)
        record = store.add(content=text, link=link, source=source, status="pending")
        return CaptureResult(record=record, duplicate=record is None, ai_error=str(exc))
    except Exception as exc:  # noqa: BLE001
        record = store.add(content=text, link=link, source=source, status="failed")
        return CaptureResult(record=record, duplicate=record is None, ai_error=str(exc))


def print_record_added(record: Record) -> None:
    """Render a newly added record."""
    console.print("\n[green]OK[/green] Recorded")
    console.print(f"[cyan]ID:[/cyan] {record.id}")
    console.print(f"[cyan]Summary:[/cyan] {record.summary or 'Pending analysis'}")
    console.print(f"[cyan]Why:[/cyan] {record.why_saved or 'Pending analysis'}")
    console.print(f"[cyan]Context:[/cyan] {record.context or 'Pending'}")
    topics = ", ".join(record.topics) if record.topics else "Pending"
    actions = ", ".join(record.actions) if record.actions else "Pending"
    console.print(f"[cyan]Topics:[/cyan] {topics}")
    console.print(f"[cyan]Next:[/cyan] {actions}\n")


def print_capture_status(result: CaptureResult) -> None:
    """Render capture-specific status details."""
    if result.record is None and result.duplicate:
        console.print("[yellow]Skipped duplicate record.[/yellow]")
        return

    assert result.record is not None
    print_record_added(result.record)

    if result.ai_used:
        console.print("[green]AI enrichment applied.[/green]\n")
        return

    if result.ai_error:
        console.print(
            "[yellow]Saved original content, but AI analysis was unavailable.[/yellow]"
        )
        console.print(f"[dim]{result.ai_error}[/dim]\n")


def print_record_list(records: Iterable[Record], *, title: str = "Records") -> None:
    """Render a list of records as a table."""
    rows = list(records)
    if not rows:
        console.print(f"\n[bold]{title}:[/bold]")
        console.print("  No records found.\n")
        return

    table = Table(title=title)
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Created", style="dim", no_wrap=True)
    table.add_column("Status", style="magenta", no_wrap=True)
    table.add_column("Content")

    for record in rows:
        table.add_row(
            record.id[:8],
            record.created_at.replace("T", " ", 1)[:16],
            record.status,
            record.content,
        )

    console.print()
    console.print(table)
    console.print()


def print_stats(stats: dict[str, int]) -> None:
    """Render record statistics."""
    console.print(
        "\n[bold]Statistics:[/bold]\n\n"
        f"  Total records: {stats['total']}\n"
        f"  Pending: {stats['pending']}\n"
        f"  Confirmed: {stats['confirmed']}\n"
        f"  Failed: {stats['failed']}\n"
        f"  Today: {stats['today']}\n"
    )


def print_healthcheck_report(report: HealthcheckReport) -> None:
    """Render provider healthcheck results."""
    table = Table(title="MuseGent LLM Healthcheck")
    table.add_column("Role", style="cyan", no_wrap=True)
    table.add_column("Provider")
    table.add_column("Model")
    table.add_column("Ready", no_wrap=True)
    table.add_column("OK", no_wrap=True)
    table.add_column("Latency", no_wrap=True)
    table.add_column("Error")

    for check in report.checks:
        table.add_row(
            check.role,
            check.provider,
            check.model,
            "yes" if check.ready else "no",
            "yes" if check.ok else "no",
            "-" if check.latency_ms is None else f"{check.latency_ms} ms",
            check.error or "-",
        )

    console.print()
    console.print(table)
    console.print(f"[dim]Config file:[/dim] {report.config_path}")
    console.print()


@app.callback(invoke_without_command=True)
def cli_callback(ctx: typer.Context) -> None:
    """Run REPL mode when no subcommand is provided."""
    if ctx.invoked_subcommand is None:
        from musegent.cli.repl import run_repl

        run_repl()


@app.command()
def repl() -> None:
    """Start interactive REPL mode."""
    from musegent.cli.repl import run_repl

    run_repl()


@app.command()
def add(
    text: str = typer.Argument(..., help="Text content to capture."),
    link: str | None = typer.Option(None, "--link", "-l", help="Optional source link."),
    source: str = typer.Option("cli", "--source", help="Capture source channel."),
    as_json: bool = typer.Option(False, "--json", help="Render JSON output."),
) -> None:
    """Add a new record to storage."""
    store = ensure_store()
    result = capture_record(store, text=text, link=link, source=source)

    if result.duplicate:
        console.print("[yellow]Skipped duplicate record.[/yellow]")
        raise typer.Exit(code=0)

    if as_json:
        payload = {
            "record": None if result.record is None else result.record.to_dict(),
            "ai_used": result.ai_used,
            "ai_error": result.ai_error,
        }
        console.print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print_capture_status(result)


@app.command("list")
def list_records(
    today: bool = typer.Option(False, "--today", help="Show only today's records."),
    limit: int = typer.Option(20, "--limit", min=1, help="Maximum records to show."),
    status: str | None = typer.Option(None, "--status", help="Filter by record status."),
    source: str | None = typer.Option(None, "--source", help="Filter by source channel."),
    as_json: bool = typer.Option(False, "--json", help="Render JSON output."),
) -> None:
    """List stored records."""
    store = ensure_store()
    records = store.list_today() if today else store.list_records(limit=limit, status=status, source=source)
    if today:
        records = records[:limit]

    if as_json:
        console.print(
            json.dumps([record.to_dict() for record in records], ensure_ascii=False, indent=2)
        )
        return

    title = "Today's Records" if today else "Records"
    print_record_list(records, title=title)


@app.command()
def recall(
    query: str = typer.Argument(..., help="Search query."),
    limit: int = typer.Option(20, "--limit", min=1, help="Maximum records to show."),
    as_json: bool = typer.Option(False, "--json", help="Render JSON output."),
) -> None:
    """Search stored records by keyword."""
    store = ensure_store()
    records = store.search(query, limit=limit)

    if as_json:
        console.print(
            json.dumps([record.to_dict() for record in records], ensure_ascii=False, indent=2)
        )
        return

    print_record_list(records, title=f"Search: {query}")


@app.command()
def stats(as_json: bool = typer.Option(False, "--json", help="Render JSON output.")) -> None:
    """Show record statistics."""
    store = ensure_store()
    result = store.stats()

    if as_json:
        console.print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print_stats(result)


@app.command()
def healthcheck(
    as_json: bool = typer.Option(False, "--json", help="Render JSON output."),
) -> None:
    """Run a lightweight healthcheck against configured LLM providers."""
    try:
        report = LLMHealthcheck.from_config().run()
    except ValueError as exc:
        console.print(f"[yellow]{exc}[/yellow]")
        raise typer.Exit(code=2) from exc

    if as_json:
        console.print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return

    print_healthcheck_report(report)


@app.command()
def connect(
    provider: str | None = typer.Option(None, "--provider", help="Primary provider key."),
    model: str | None = typer.Option(None, "--model", help="Primary model name."),
    base_url: str | None = typer.Option(None, "--base-url", help="Primary model base URL."),
    fallback_provider: str | None = typer.Option(
        None,
        "--fallback-provider",
        help="Fallback provider key.",
    ),
    fallback_model: str | None = typer.Option(
        None,
        "--fallback-model",
        help="Fallback model name.",
    ),
    fallback_base_url: str | None = typer.Option(
        None,
        "--fallback-base-url",
        help="Fallback model base URL.",
    ),
    no_fallback: bool = typer.Option(
        False,
        "--no-fallback",
        help="Remove any saved fallback model.",
    ),
) -> None:
    """Configure primary and fallback LLM connections."""
    store = LLMSettingsStore()
    existing = store.load()

    try:
        settings = run_connect_wizard(
            console,
            store,
            current_settings=existing,
            primary_provider=provider,
            primary_model=model,
            primary_base_url=base_url,
            fallback_provider=fallback_provider,
            fallback_model=fallback_model,
            fallback_base_url=fallback_base_url,
            keep_existing_fallback=existing is not None and not no_fallback,
            clear_fallback=no_fallback,
        )
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc

    path = store.save(settings)
    console.print(f"\n[green]LLM connection saved.[/green] {path}\n")
    print_llm_config(console)


@app.command("config")
def show_config(
    as_json: bool = typer.Option(False, "--json", help="Render JSON output."),
) -> None:
    """Show the active LLM connection settings."""
    print_llm_config(console, as_json=as_json)
