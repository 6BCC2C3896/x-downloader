"""'merge-db' 命令 — 把一个 SQLite 相册数据库合并到另一个。"""
from __future__ import annotations

from pathlib import Path

import click
from rich.table import Table

from .._helpers import console, _fmt_bytes
from ..config import load_config


@click.command("merge-db")
@click.option("--from", "from_db", required=True,
              type=click.Path(exists=True, dir_okay=False, resolve_path=True),
              help="要合并的源 DB 文件。")
@click.option("--to", "to_db", default=None,
              help="合并到的目标 DB 文件（默认使用 config 中的 db_path）。")
@click.option("--yes", "-y", is_flag=True, default=False, help="跳过确认提示。")
def cmd_merge_db(from_db: str, to_db: str | None, yes: bool) -> None:
    """把 --from DB 合并到 --to DB。

    重复记录（相同推文 + 文件名）会被跳过，不会覆盖目标中的现有数据。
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
            "[red]✗ 未指定目标 DB。[/red] "
            "传入 [bold]--to PATH[/bold] 或设置 [bold]config --db[/bold]。"
        )
        raise SystemExit(1)

    console.print(f"  来源 : [bold]{src_path}[/bold]")
    console.print(f"  目标 : [bold]{dst_path}[/bold]")

    if not yes:
        click.confirm("\n继续合并？", abort=True)

    if not dst_path.is_file():
        console.print(f"[dim]目标 DB 尚不存在 — 正在创建 {dst_path}[/dim]")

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
