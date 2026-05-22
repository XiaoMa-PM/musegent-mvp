"""MuseGent CLI REPL interface."""

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule

from musegent.cli.app import (
    capture_record,
    ensure_store,
    print_capture_status,
    print_healthcheck_report,
    print_record_list,
    print_stats,
)
from musegent.cli.llm_setup import print_llm_config, print_llm_status_hint, run_connect_wizard
from musegent.llm.healthcheck import LLMHealthcheck
from musegent.llm.settings import LLMSettingsStore

console = Console()


class MuseGentREPL:
    """MuseGent interactive REPL."""

    BANNER = """
+===============================
|       M u s e G e n t       |
+===============================

     +---------------------+
     |  YOUR CREATIVE     |   Your Spark Brain
     |      LOG           |
     +---------------------+"""

    def __init__(self) -> None:
        self.console = console
        self.running = True
        self.store = ensure_store()

    def print_banner(self) -> None:
        """Print the welcome banner."""
        self.console.print(self.BANNER, style="bold cyan")
        self.console.print(Rule(style="dim"))
        self.console.print("CLI v1.0.0  /help for commands  /healthcheck for LLM status")
        self.console.print(Rule())

    def print_welcome(self) -> None:
        """Print welcome message."""
        panel = Panel(
            "[bold cyan]MuseGent REPL[/bold cyan]\nType content to capture it quickly, or use [bold]/help[/bold] for commands.",
            title="Welcome",
            border_style="cyan",
        )
        self.console.print(panel)
        print_llm_status_hint(self.console)

    def print_help(self) -> None:
        """Print help information."""
        help_text = """
[bold]Commands[/bold]

  [bold cyan]/add <text>[/bold cyan]          Add a new record
  [bold cyan]/list[/bold cyan]                List recent records
  [bold cyan]/list --today[/bold cyan]        List today's records
  [bold cyan]/recall <query>[/bold cyan]      Search records
  [bold cyan]/stats[/bold cyan]               Show record statistics
  [bold cyan]/config[/bold cyan]              Show LLM configuration
  [bold cyan]/healthcheck[/bold cyan]         Check provider connectivity
  [bold cyan]/connect[/bold cyan]             Launch the LLM setup wizard
  [bold cyan]/help[/bold cyan]                Show this help
  [bold cyan]/exit[/bold cyan]                Exit MuseGent

[bold]Quick Capture[/bold]
  Type any text directly to save it immediately.
"""
        panel = Panel(help_text.strip(), title="Help", border_style="green")
        self.console.print(panel)

    def print_prompt(self) -> None:
        """Print the input prompt."""
        self.console.print("[bold cyan]MuseGent[/bold cyan] > ", end="")

    def process_input(self, text: str) -> bool:
        """Process user input. Returns False when REPL should exit."""
        text = text.strip()

        if not text:
            return True
        if text == "/exit":
            self.console.print("[yellow]Goodbye![/yellow]")
            return False
        if text == "/help":
            self.print_help()
            return True
        if text.startswith("/add "):
            self._handle_add(text[5:])
            return True
        if text == "/list":
            self._handle_list(today=False)
            return True
        if text == "/list --today":
            self._handle_list(today=True)
            return True
        if text.startswith("/recall "):
            self._handle_recall(text[8:])
            return True
        if text == "/stats":
            self._handle_stats()
            return True
        if text == "/config":
            self._handle_config()
            return True
        if text == "/healthcheck":
            self._handle_healthcheck()
            return True
        if text == "/connect":
            self._handle_connect()
            return True

        self._handle_add(text)
        return True

    def _handle_add(self, content: str) -> None:
        """Handle /add command."""
        result = capture_record(self.store, text=content)
        if result.duplicate:
            self.console.print("\n[yellow]Skipped duplicate record.[/yellow]\n")
            return
        print_capture_status(result)

    def _handle_list(self, today: bool = False) -> None:
        """Handle /list command."""
        records = self.store.list_today() if today else self.store.list_records()
        title = "Today's Records" if today else "Records"
        print_record_list(records, title=title)

    def _handle_recall(self, query: str) -> None:
        """Handle /recall command."""
        print_record_list(self.store.search(query), title=f"Search: {query}")

    def _handle_stats(self) -> None:
        """Handle /stats command."""
        print_stats(self.store.stats())

    def _handle_config(self) -> None:
        """Handle /config command."""
        print_llm_config(self.console)

    def _handle_healthcheck(self) -> None:
        """Handle /healthcheck command."""
        try:
            report = LLMHealthcheck.from_config().run()
        except ValueError as exc:
            self.console.print(f"\n[yellow]{exc}[/yellow]\n")
            return
        print_healthcheck_report(report)

    def _handle_connect(self) -> None:
        """Handle /connect command."""
        store = LLMSettingsStore()
        try:
            settings = run_connect_wizard(self.console, store, current_settings=store.load())
        except ValueError as exc:
            self.console.print(f"\n[red]{exc}[/red]\n")
            return

        path = store.save(settings)
        self.console.print(f"\n[green]LLM connection saved.[/green] {path}\n")
        print_llm_config(self.console)

    def run(self) -> None:
        """Run the REPL."""
        self.print_banner()
        self.print_welcome()

        while self.running:
            try:
                self.print_prompt()
                text = input()
                if not self.process_input(text):
                    self.running = False
            except KeyboardInterrupt:
                self.console.print("\n[yellow]Goodbye![/yellow]")
                break
            except EOFError:
                break


def run_repl() -> None:
    """Entry point for REPL."""
    repl = MuseGentREPL()
    repl.run()
