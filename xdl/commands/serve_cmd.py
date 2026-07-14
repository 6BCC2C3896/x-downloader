"""'serve' 命令 — 启动本地 HTTP 服务器浏览相册。"""
from __future__ import annotations

import click


@click.command("serve")
@click.argument("path")
@click.option("--port", default=0, type=int, help="监听端口（0 = 自动选择）")
def cmd_serve(path: str, port: int) -> None:
    """启动本地 HTTP 服务器浏览相册。

    PATH 可以是 .db 文件（从数据库读取）或 .xgal 文件（从二进制格式读取）。
    """
    from ..serve import serve
    serve(path, port=port)
