"""'update-ids' command — fetch the latest GraphQL query IDs and save them."""
from __future__ import annotations

import asyncio
from typing import Optional

import click
from rich.table import Table

from .._fetch_ids import TARGETS, fetch_ids
from .._helpers import console
from ..config import get_config_path, load_config, save_config


@click.command("update-ids")
@click.option(
    "--proxy", default=None,
    help='Proxy URL (defaults to the configured proxy), '
         'e.g. "http://127.0.0.1:7890" or "socks5://127.0.0.1:1080"',
)
@click.option(
    "--dry-run", is_flag=True, default=False,
    help="Show the fetched IDs without writing them to the config",
)
@click.option(
    "--yes", "-y", "assume_yes", is_flag=True, default=False,
    help="Skip the confirmation prompt and save immediately",
)
@click.option(
    "--debug", is_flag=True, default=False,
    help="Print the JS-bundle scan progress",
)
def cmd_update_ids(
    proxy: Optional[str],
    dry_run: bool,
    assume_yes: bool,
    debug: bool,
) -> None:
    """Auto-fetch current X GraphQL query IDs from the web client and update config.

    X periodically rotates these IDs; when downloads start failing this command
    refreshes them in one step (replaces the manual _fetch_ids.py workflow).
    """
    cfg = load_config()
    effective_proxy = proxy if proxy is not None else (cfg.get("proxy") or None)
    current: dict[str, str] = dict(cfg.get("query_ids", {}))

    console.print(f"[dim]Using proxy: {effective_proxy or '(none)'}[/dim]")

    _on_progress = (lambda m: console.print(f"[dim]{m}[/dim]")) if debug else None

    try:
        with console.status("[bold]Fetching latest query IDs from x.com…[/bold]"):
            found = asyncio.run(fetch_ids(effective_proxy, _on_progress))
    except Exception as exc:  # network/proxy/TLS failures
        console.print(f"[bold red]Failed to fetch query IDs:[/bold red] {exc}")
        raise SystemExit(1)

    if not found:
        console.print(
            "[bold red]No query IDs found.[/bold red] "
            "X may have changed their JS bundle structure.\n"
            "Try copying the IDs manually from browser DevTools → Network, then run:\n"
            '  [dim]xdl config --query-id "UserTweets=<ID>"[/dim]'
        )
        raise SystemExit(1)

    # Build a comparison table: name | current | fetched | status
    table = Table(title="GraphQL Query IDs", show_lines=False)
    table.add_column("Name", style="cyan", no_wrap=True)
    table.add_column("Current")
    table.add_column("Fetched")
    table.add_column("Status", no_wrap=True)

    changed: dict[str, str] = {}
    missing: list[str] = []
    for name in TARGETS:
        old = current.get(name, "")
        new = found.get(name, "")
        if not new:
            missing.append(name)
            table.add_row(name, old or "[dim](unset)[/dim]", "[dim]—[/dim]", "[yellow]not found[/yellow]")
        elif new == old:
            table.add_row(name, old, new, "[dim]unchanged[/dim]")
        else:
            changed[name] = new
            table.add_row(
                name, old or "[dim](unset)[/dim]", new, "[green]updated[/green]"
            )

    console.print(table)

    if missing:
        console.print(
            f"[yellow]⚠ Could not locate {len(missing)} ID(s): "
            f"{', '.join(missing)}. Existing values are kept.[/yellow]"
        )

    if not changed:
        console.print("[green]✓ All query IDs are already up to date.[/green]")
        return

    if dry_run:
        console.print(
            f"[dim]Dry run — {len(changed)} ID(s) would be updated. "
            "Re-run without --dry-run to save.[/dim]"
        )
        return

    if not assume_yes and not click.confirm(
        f"Update {len(changed)} query ID(s) in config?", default=True
    ):
        console.print("[yellow]Aborted. No changes written.[/yellow]")
        return

    current.update(changed)
    cfg["query_ids"] = current
    save_config(cfg)
    console.print(
        f"[green]✓ Updated {len(changed)} query ID(s).[/green]\n"
        f"Config path: [dim]{get_config_path()}[/dim]"
    )
