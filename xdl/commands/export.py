"""'export' 命令 — 将 SQLite DB 导出为文件夹结构。"""
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console(legacy_windows=False)


@click.command("export")
@click.argument("db_path", type=click.Path(exists=True))
@click.option("--output", default=None, help="输出目录（默认：DB 文件所在目录）")
def cmd_export(db_path: str, output: str | None) -> None:
    """将 SQLite .db 文件导出为文件夹结构。"""
    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    out_dir = Path(output).expanduser().resolve() if output else db.parent / db.stem
    out_dir.mkdir(parents=True, exist_ok=True)

    store = SQLiteStore(db)
    users = store.list_users_with_previews(preview_limit=0)

    if not users:
        console.print("[yellow]数据库中未找到用户。[/yellow]")
        return

    total_files = 0
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
        task = progress.add_task("导出中...", total=len(users))
        for u in users:
            uid = u["user_id"]
            screen = u["screen_name"] or uid
            display = u["display_name"] or screen
            folder_path = out_dir / f"{display}_{screen}_{uid}"
            folder_path.mkdir(parents=True, exist_ok=True)
            for row in store.list_media(uid):
                data = store.get_media_blob(uid, row["filename"])
                if data:
                    (folder_path / row["filename"]).write_bytes(data)
                    total_files += 1
            progress.update(task, advance=1, description=f"已导出 @{screen}")

    store.close_all()
    console.print(f"\n[green]✓ 已导出[/green] {total_files} 个文件来自 {len(users)} 位用户到 {out_dir}")
