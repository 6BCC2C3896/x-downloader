"""'convert' 命令 — 在文件夹模式和 SQLite 模式之间转换。"""
from __future__ import annotations

from pathlib import Path

import click

from .._helpers import console, _fmt_bytes
from ..gallery import generate_gallery


@click.command("convert")
@click.argument("src")
@click.argument("dst")
def cmd_convert(src: str, dst: str) -> None:
    """在文件夹模式和 SQLite 模式之间转换。

    \b
    SRC → DST 自动检测：
      文件夹  →  .db 文件   : 把所有图片导入 SQLite
      .db 文件  →  文件夹   : 把数据库中所有图片导出到文件夹树
    """
    src_p = Path(src).expanduser().resolve()
    dst_p = Path(dst).expanduser().resolve()

    if src_p.is_dir() and (dst_p.suffix == ".db" or not dst_p.exists()):
        _convert_folder_to_sqlite(src_p, dst_p)
    elif src_p.suffix == ".db" and src_p.is_file():
        _convert_sqlite_to_folder(src_p, dst_p)
    else:
        console.print(
            "[red]无法确定转换方向。[/red]\n"
            "  文件夹 → SQLite: [dim]convert <output_dir> <file.db>[/dim]\n"
            "  SQLite → 文件夹: [dim]convert <file.db> <output_dir>[/dim]"
        )
        raise SystemExit(1)


def _convert_folder_to_sqlite(src_dir: Path, dst_db: Path) -> None:
    """Legacy folder import has been moved to ``import-folder`` command."""
    console.print(
        "[yellow]文件夹 → SQLite 导入已迁移到:[/yellow]\n"
        f"  [bold]xdl import-folder {src_dir} --db {dst_db} --user-id <用户>[/bold]\n"
        "  或 [bold]--new-user --display-name <显示名>[/bold]"
    )
    raise SystemExit(1)


def _convert_sqlite_to_folder(src_db: Path, dst_dir: Path) -> None:
    """把 SQLite 存储导出为文件夹相册。"""
    from ..store import SQLiteStore
    from ..media_parser import _safe_name as _sfn
    from rich.progress import Progress, SpinnerColumn, BarColumn, TaskProgressColumn, TextColumn

    store = SQLiteStore(src_db)
    users = store.list_users()
    if not users:
        console.print("[yellow]No media found in the database.[/yellow]")
        return

    total = sum(u["media_count"] for u in users)
    console.print(
        f"[cyan]Extracting {total} files from {len(users)} users "
        f"into [bold]{dst_dir}[/bold]…[/cyan]"
    )
    dst_dir.mkdir(parents=True, exist_ok=True)

    extracted = 0
    skipped = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Extracting…", total=total)
        for u in users:
            safe_display = _sfn(u["display_name"] or u["screen_name"] or u["user_id"])
            folder_name = f"{safe_display}_{u['screen_name'] or ''}_{u['user_id']}"
            folder_path = dst_dir / folder_name
            folder_path.mkdir(parents=True, exist_ok=True)
            for m in store.list_media(u["user_id"]):
                dest = folder_path / m["filename"]
                if dest.exists():
                    skipped += 1
                else:
                    data = store.get_media_blob(u["user_id"], m["filename"])
                    if data:
                        dest.write_bytes(data)
                        extracted += 1
                progress.advance(task_id)

    generate_gallery(dst_dir)
    console.print(
        f"[green]Extracted:[/green] [bold]{extracted}[/bold]   "
        f"[dim]Skipped (already exists):[/dim] {skipped}\n"
        f"Output: [dim]{dst_dir}[/dim]"
    )
