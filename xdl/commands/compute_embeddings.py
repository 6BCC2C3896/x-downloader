"""'compute-embeddings' 命令 — 为已有 DB 中的图片计算 CLIP 向量。"""
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console

console = Console(legacy_windows=False)


@click.command("compute-embeddings")
@click.argument("db_path", type=click.Path(exists=True))
def cmd_compute_embeddings(db_path: str) -> None:
    """为 SQLite DB 中所有图片计算 CLIP 向量，用于搜索功能。"""
    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    store = SQLiteStore(db)

    missing = store.count_missing_embeddings()
    if missing == 0:
        store.close_all()
        console.print("[yellow]所有图片已有向量，无需计算。[/yellow]")
        return

    console.print("[cyan]正在加载中文 CLIP 模型…[/cyan]")
    from ..clip_encoder import encode_text
    encode_text("预热")

    console.print("[cyan]正在计算向量…[/cyan]")
    count = store.compute_missing_embeddings()

    store.close_all()
    if count > 0:
        console.print(f"[green]✓ 已为 {count} 张图片计算向量[/green]")
    else:
        console.print("[yellow]所有图片已有向量，无需计算。[/yellow]")
