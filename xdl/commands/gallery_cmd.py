"""'gallery' 命令 — 旧版占位命令（文件夹模式已移除）。"""
from __future__ import annotations

from typing import Optional

import click

from .._helpers import console


@click.command("gallery")
@click.option("--output", default=None, help="（已废弃 — 文件夹模式已移除）")
def cmd_gallery(output: Optional[str]) -> None:
    """（已废弃）文件夹模式相册生成已移除。

    请使用 ``xdl serve <db>`` 在浏览器中浏览 SQLite 相册数据库。
    """
    console.print(
        "[yellow]'gallery' 命令已废弃 — 文件夹模式已移除。[/yellow]\n"
        "请改用 [bold]xdl serve <db>[/bold] 在浏览器中浏览媒体相册。"
    )
