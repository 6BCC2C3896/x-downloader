"""'serve' 命令 — 启动本地 HTTP 服务器浏览相册。"""
from __future__ import annotations

import click


@click.command("serve")
@click.argument("path")
@click.option("--port", default=0, type=int, help="监听端口（0 = 自动选择）")
def cmd_serve(path: str, port: int) -> None:
    """启动本地 HTTP 服务器浏览相册。

    PATH 必须是 .db 文件 — 图片从数据库中读取并返回。
    """
    from ..serve import serve
    serve(path, port=port)
