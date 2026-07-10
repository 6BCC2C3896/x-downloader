"""'stats' 命令 — 显示 SQLite 相册数据库的下载统计。"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import click
from rich.table import Table

from .._helpers import _fmt_bytes, console
from ..config import load_config


@click.command("stats")
@click.argument("db", required=False, default=None)
def cmd_stats(db: Optional[str]) -> None:
    """显示 SQLite 相册数据库的下载统计。

    DB 默认使用 config 中的 db_path（或 output_dir/x-gallery.db）。
    """
    from ..store import SQLiteStore

    cfg = load_config()
    if db:
        db_path = Path(db).expanduser().resolve()
    else:
        db_path_str = cfg.get("db_path", "")
        if db_path_str:
            db_path = Path(db_path_str)
        else:
            output_dir = cfg.get("output_dir", "")
            db_path = Path(output_dir) / "x-gallery.db" if output_dir else None

    if not db_path or not db_path.is_file():
        console.print(
            "[red]✗ 未找到数据库。[/red] "
            "传入 [bold].db[/bold] 文件或设置 [bold]config --db[/bold]。"
        )
        raise SystemExit(1)

    store = SQLiteStore(db_path)
    users = store.list_users_with_stats()
    if not users:
        console.print("[yellow]数据库中没有数据。[/yellow]")
        return

    table = Table(title=f"X Gallery 统计 — {db_path.name}", show_lines=False)
    table.add_column("用户", style="bold", no_wrap=True)
    table.add_column("@Handle", style="dim")
    table.add_column("合计", justify="right")
    table.add_column("图片", justify="right")
    table.add_column("GIF", justify="right")
    table.add_column("视频", justify="right")
    table.add_column("大小", justify="right")

    total_files = 0
    total_bytes = 0
    total_photos = total_gifs = total_videos = 0
    for u in users:
        total_files += u["file_count"]
        total_bytes += u["total_bytes"]
        total_photos += u.get("photo_count", 0)
        total_gifs += u.get("gif_count", 0)
        total_videos += u.get("video_count", 0)
        table.add_row(
            u["display_name"] or u["screen_name"] or u["user_id"],
            f"@{u['screen_name']}" if u["screen_name"] else u["user_id"],
            str(u["file_count"]),
            str(u.get("photo_count", 0)) if u.get("photo_count") else "[dim]—[/dim]",
            str(u.get("gif_count", 0)) if u.get("gif_count") else "[dim]—[/dim]",
            str(u.get("video_count", 0)) if u.get("video_count") else "[dim]—[/dim]",
            _fmt_bytes(u["total_bytes"]),
        )

    table.add_section()
    table.add_row(
        "[bold]合计[/bold]", "",
        f"[bold]{total_files}[/bold]",
        f"[bold]{total_photos}[/bold]",
        f"[bold]{total_gifs}[/bold]",
        f"[bold]{total_videos}[/bold]",
        f"[bold]{_fmt_bytes(total_bytes)}[/bold]",
    )
    console.print(table)


@click.command("rebuild-stats")
@click.argument("db", required=False, default=None)
def cmd_rebuild_stats(db: Optional[str]) -> None:
    """重建 user_stats 缓存表（升级后或 serve 变慢时使用）。"""
    from ..store import SQLiteStore

    cfg = load_config()
    if db:
        db_path = Path(db).expanduser().resolve()
    else:
        db_path_str = cfg.get("db_path", "")
        if db_path_str:
            db_path = Path(db_path_str)
        else:
            output_dir = cfg.get("output_dir", "")
            db_path = Path(output_dir) / "x-gallery.db" if output_dir else None

    if not db_path or not db_path.is_file():
        console.print(
            "[red]✗ 未找到数据库。[/red] "
            "传入 [bold].db[/bold] 文件或设置 [bold]config --db[/bold]。"
        )
        raise SystemExit(1)

    store = SQLiteStore(db_path)
    with console.status(f"[cyan]正在重建 {db_path.name} 的 user_stats…[/cyan]"):
        n = store.rebuild_user_stats()
    console.print(f"[green]✓ 已重建 user_stats — {n} 位用户。[/green]")
