"""'merge-db' command — merge one SQLite gallery DB into another."""
from __future__ import annotations

from pathlib import Path

import click
from rich.table import Table

from .._helpers import console, _fmt_bytes
from ..config import load_config


@click.command("merge-db")
@click.option("--from", "from_db", required=True,
              type=click.Path(exists=True, dir_okay=False, resolve_path=True),
              help="Source DB file to merge from.")
@click.option("--to", "to_db", default=None,
              help="Target DB file to merge into (defaults to config db_path).")
@click.option("--yes", "-y", is_flag=True, default=False, help="Skip confirmation prompt.")
def cmd_merge_db(from_db: str, to_db: str | None, yes: bool) -> None:
    """Merge --from DB into --to DB.

    Duplicate records (same tweet + filename) are skipped so existing data in
    the target is never overwritten.
    """
    from ..store import SQLiteStore

    src_path = Path(from_db)

    cfg = load_config()
    if to_db:
        dst_path = Path(to_db).expanduser().resolve()
    else:
        db_path_str = cfg.get("db_path", "")
        if db_path_str:
            dst_path = Path(db_path_str)
        else:
            output_dir = cfg.get("output_dir", "")
            dst_path = Path(output_dir) / "x-gallery.db" if output_dir else None

    if not dst_path:
        console.print(
            "[red]✗ Target DB not specified.[/red] "
            "Pass [bold]--to PATH[/bold] or set [bold]config --db[/bold]."
        )
        raise SystemExit(1)

    console.print(f"  From : [bold]{src_path}[/bold]")
    console.print(f"  To   : [bold]{dst_path}[/bold]")

    if not yes:
        click.confirm("\n继续合并？", abort=True)

    if not dst_path.is_file():
        console.print(f"[dim]Target DB does not exist yet — creating {dst_path}[/dim]")

    store = SQLiteStore(dst_path)

    # Snapshot stats before merge
    before = store.stats()

    try:
        counts = store.merge_from(src_path)
    except FileNotFoundError as exc:
        console.print(f"[red]✗ {exc}[/red]")
        raise SystemExit(1)

    # Snapshot stats after merge
    after = store.stats()

    # Build before/after comparison table
    table = Table(title="合并结果", show_header=True)
    table.add_column("指标", style="bold")
    table.add_column("合并前", justify="right")
    table.add_column("合并后", justify="right")
    table.add_column("新增", justify="right", style="green")

    def _delta(key: str, new_rows: int | None = None) -> None:
        b, a = before.get(key, 0), after.get(key, 0)
        delta = f"+{a - b}" if a > b else str(a - b)
        table.add_row(key, str(b), str(a), delta)

    _delta("total_files")
    _delta("unique_authors")
    table.add_section()
    table.add_row("media 新增", "—", "—", f"+{counts['media']}")
    table.add_row("users 新增", "—", "—", f"+{counts['users']}")
    table.add_row("thumbnails 新增", "—", "—", f"+{counts['thumbnails']}")

    console.print(table)
    console.print(
        f"[green]✓ 合并完成。共新增 {counts['media']} 条媒体记录，"
        f"{counts['users']} 条用户记录。[/green]"
    )
