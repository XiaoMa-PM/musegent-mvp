"""CLI helpers for MuseGent's provider setup flow."""

from __future__ import annotations

from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from musegent.llm.registry import ProviderSpec, provider_registry
from musegent.llm.settings import (
    LLMSettings,
    LLMSettingsStore,
    ModelSelection,
    build_selection,
    resolve_llm_settings,
)


def run_connect_wizard(
    console: Console,
    store: LLMSettingsStore,
    *,
    current_settings: LLMSettings | None = None,
    primary_provider: str | None = None,
    primary_model: str | None = None,
    primary_base_url: str | None = None,
    fallback_provider: str | None = None,
    fallback_model: str | None = None,
    fallback_base_url: str | None = None,
    keep_existing_fallback: bool = True,
    clear_fallback: bool = False,
) -> LLMSettings:
    """Collect and validate provider selections for primary/fallback models."""
    del store  # Reserved for future wizard steps that may inspect runtime state.

    existing_primary = None if current_settings is None else current_settings.primary
    existing_fallback = None if current_settings is None else current_settings.fallback

    interactive_primary = primary_provider is None or primary_model is None
    if interactive_primary:
        console.print("\n[bold]MuseGent 模型接入向导[/bold]")
        console.print("先配置主模型，再决定是否需要备用模型。\n")

    primary = _resolve_selection_input(
        console,
        role_name="主模型",
        existing=existing_primary,
        provider_value=primary_provider,
        model_value=primary_model,
        base_url_value=primary_base_url,
        interactive=interactive_primary,
    )

    if clear_fallback:
        fallback = None
    else:
        fallback = _resolve_fallback(
            console,
            existing=existing_fallback,
            provider_value=fallback_provider,
            model_value=fallback_model,
            base_url_value=fallback_base_url,
            keep_existing=keep_existing_fallback,
            interactive=interactive_primary,
        )

    return LLMSettings(primary=primary, fallback=fallback)


def print_llm_config(console: Console, *, as_json: bool = False) -> bool:
    """Render the active LLM configuration. Returns True when config exists."""
    settings = resolve_llm_settings()
    if settings is None:
        if as_json:
            console.print("{}")
        else:
            console.print(
                "\n[yellow]LLM 尚未配置。[/yellow] 运行 `musegent connect` 或在 REPL 输入 `/connect`。\n"
            )
        return False

    if as_json:
        import json

        console.file.write(json.dumps(settings.to_dict(), ensure_ascii=False, indent=2) + "\n")
        return True

    table = Table(title="MuseGent LLM 配置")
    table.add_column("Role", style="cyan", no_wrap=True)
    table.add_column("Provider")
    table.add_column("Model")
    table.add_column("Base URL")
    table.add_column("Credential")
    table.add_column("Ready", no_wrap=True)

    table.add_row(*_format_row("Primary", settings.primary))
    if settings.fallback is not None:
        table.add_row(*_format_row("Fallback", settings.fallback))

    console.print()
    console.print(table)
    console.print(f"[dim]Config file:[/dim] {settings.path}")
    console.print()
    return True


def print_llm_status_hint(console: Console) -> None:
    """Render a compact status hint for the REPL welcome flow."""
    settings = resolve_llm_settings()
    if settings is None:
        console.print(
            "[yellow]LLM 未配置。[/yellow] 输入 [bold]/connect[/bold] 启动模型接入向导。"
        )
        return

    ready_text = "[green]ready[/green]" if settings.primary.ready else "[yellow]needs setup[/yellow]"
    console.print(
        f"[dim]LLM:[/dim] {settings.primary.provider_title} / {settings.primary.model}  {ready_text}"
    )


def _resolve_fallback(
    console: Console,
    *,
    existing: ModelSelection | None,
    provider_value: str | None,
    model_value: str | None,
    base_url_value: str | None,
    keep_existing: bool,
    interactive: bool,
) -> ModelSelection | None:
    if provider_value is not None or model_value is not None:
        if provider_value is None or model_value is None:
            raise ValueError("Fallback provider and model must be provided together.")
        return _resolve_selection_input(
            console,
            role_name="备用模型",
            existing=existing,
            provider_value=provider_value,
            model_value=model_value,
            base_url_value=base_url_value,
            interactive=False,
        )

    if not interactive:
        return existing if keep_existing else None

    default = existing is not None
    wants_fallback = Confirm.ask("是否配置备用模型？", default=default)
    if not wants_fallback:
        return None

    return _resolve_selection_input(
        console,
        role_name="备用模型",
        existing=existing,
        provider_value=None,
        model_value=None,
        base_url_value=None,
        interactive=True,
    )


def _resolve_selection_input(
    console: Console,
    *,
    role_name: str,
    existing: ModelSelection | None,
    provider_value: str | None,
    model_value: str | None,
    base_url_value: str | None,
    interactive: bool,
) -> ModelSelection:
    if interactive:
        provider = _prompt_provider(console, role_name, existing.provider if existing else None)
        spec = provider_registry.get(provider)
        default_model = model_value or (existing.model if existing else spec.example_model)
        model = Prompt.ask(f"{role_name} model", default=default_model).strip()
        base_url = _prompt_base_url(
            role_name=role_name,
            spec=spec,
            current=base_url_value or (existing.base_url if existing else None),
        )
        return build_selection(provider=provider, model=model, base_url=base_url)

    provider = provider_value if provider_value is not None else existing.provider if existing else None
    model = model_value if model_value is not None else existing.model if existing else None
    base_url = base_url_value if base_url_value is not None else existing.base_url if existing else None
    if provider is None or model is None:
        raise ValueError(f"{role_name} provider and model are required.")
    return build_selection(provider=provider, model=model, base_url=base_url)


def _prompt_provider(console: Console, role_name: str, current: str | None) -> str:
    console.print(f"[bold]{role_name}[/bold] provider 选择：")
    for spec in provider_registry.list():
        console.print(f"  - {spec.key:<9} {spec.title:<8} {spec.description}")
    default = current or provider_registry.list()[0].key
    return Prompt.ask(
        f"{role_name} provider",
        choices=provider_registry.keys(),
        default=default,
        show_choices=False,
    ).strip()


def _prompt_base_url(
    *,
    role_name: str,
    spec: ProviderSpec,
    current: str | None,
) -> str | None:
    if spec.requires_base_url:
        default = current or spec.default_base_url or ""
        return Prompt.ask(f"{role_name} base URL", default=default).strip() or None

    wants_base_url = current is not None
    if not wants_base_url and spec.supports_base_url:
        wants_base_url = Confirm.ask(f"{role_name} 是否使用自定义 Base URL？", default=False)
    if not wants_base_url:
        return None

    default = current or spec.default_base_url or ""
    return Prompt.ask(f"{role_name} base URL", default=default).strip() or None


def _format_row(role: str, selection) -> tuple[str, str, str, str, str, str]:
    base_url = selection.base_url or "-"
    credential = "-"
    if selection.api_key_env:
        status = "present" if selection.api_key_present else "missing"
        credential = f"{selection.api_key_env} ({status})"
    ready = "yes" if selection.ready else "no"
    return (
        role,
        selection.provider_title,
        selection.model,
        base_url,
        credential,
        ready,
    )
