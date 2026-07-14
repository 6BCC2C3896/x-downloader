"""'init-db' 命令 — 在本地创建一个空白的 SQLite 画廊数据库。"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import click

from .._helpers import console


@click.command("init-db")
@click.argument("db", required=False, type=click.Path(file_okay=True, dir_okay=False, resolve_path=True))
@click.option("--force", is_flag=True, default=False, help="覆盖已存在的数据库文件。")
def cmd_init_db(db: Optional[str], force: bool) -> None:
    """创建一个空白的 SQLite 画廊数据库。

    不依赖 X 接口，适合离线/本地管理相册。创建后可以使用
    `xdl import-folder` 导入本地媒体，或使用 `xdl serve` 启动画廊。

    DB 默认路径优先从 config 中的 db_path 读取，否则使用 output_dir/x-gallery.db。
    """
    from ..config import load_config
    from ..store import SQLiteStore

    cfg = load_config()
    if db:
        db_file = Path(db).expanduser().resolve()
    else:
        db_path_str = cfg.get("db_path", "")
        if db_path_str:
            db_file = Path(db_path_str)
        else:
            output_dir = cfg.get("output_dir", "")
            db_file = Path(output_dir or ".") / "x-gallery.db"

    db_file.parent.mkdir(parents=True, exist_ok=True)

    if db_file.exists():
        if not force:
            console.print(f"[red]错误: {db_file} 已存在。使用 --force 覆盖。[/red]")
            raise SystemExit(1)
        db_file.unlink()

    store = SQLiteStore(db_file)
    store.close_all()

    console.print(f"[green]✓ 已创建空白画廊 DB:[/green] {db_file}")
    console.print("[dim]提示: 使用 xdl import-folder 导入本地媒体，或 xdl serve 启动画廊。[/dim]")
