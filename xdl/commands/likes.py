"""'likes' 命令 — 下载点赞推文中的图片/GIF/视频。"""
from __future__ import annotations

import asyncio
from typing import Optional

import click

from .._helpers import (
    _check_media_filter,
    _parse_date_option,
    console,
)
from ..client import XClient
from ._feed import FeedSpec, run_feed


@click.command("likes")
@click.option("--output", default=None, help="覆盖默认输出目录")
@click.option(
    "--limit", default=0, type=int,
    help="扫描这么多条点赞推文后停止（0 = 全部）"
)
@click.option(
    "--full", is_flag=True, default=False,
    help="忽略增量历史，重新扫描全部点赞"
)
@click.option(
    "--me", default=None,
    help="你的 X 用户名（当 get_me 自动检测失败时跳过检测）"
)
@click.option(
    "--single", is_flag=True, default=True,
    help="把所有内容存到单个 SQLite .db 文件（默认）"
)
@click.option(
    "--db", required=True,
    help=".db 文件路径（必填）"
)
@click.option(
    "--scan-delay", default=None, type=float,
    help="API 分页请求间隔秒数（默认 1.0；0 = 不等待）"
)
@click.option("--debug", is_flag=True, default=False, help="打印每次 API 请求/响应")
@click.option("--image-only", "image_only", is_flag=True, default=False,
              help="仅下载图片和 GIF（跳过视频）")
@click.option("--video-only", "video_only", is_flag=True, default=False,
              help="仅下载视频（跳过图片/GIF）")
@click.option("--since", "since", default=None, metavar="DATE",
              help="仅下载 DATE 及之后的推文（YYYY-MM-DD）")
@click.option("--until", "until", default=None, metavar="DATE",
              help="仅下载 DATE 及之前的推文（YYYY-MM-DD）")
def cmd_likes(
    output: Optional[str], limit: int, full: bool, me: Optional[str],
    single: bool, db: Optional[str],
    scan_delay: Optional[float], debug: bool,
    image_only: bool, video_only: bool,
    since: Optional[str], until: Optional[str],
) -> None:
    """下载你点赞推文中的图片/GIF/视频。

    文件保存到单个 .db 文件（--db 必填）。

    后续运行默认只拉取新增点赞（增量模式）。
    使用 --full 强制完整重新扫描。
    如果自动检测失败，可用 --me yourname 指定用户名。
    """
    try:
        _check_media_filter(image_only, video_only)
        since_date = _parse_date_option(since) if since else None
        until_date = _parse_date_option(until) if until else None
        asyncio.run(_run_likes(output, limit, full, me, single, db, scan_delay, debug, image_only, video_only, since_date, until_date))
    except RuntimeError as exc:
        console.print(f"\n[bold red]Error:[/bold red] {exc}")
        raise SystemExit(1)


async def _run_likes(
    output_override: Optional[str], limit: int, full: bool,
    me_username: Optional[str] = None,
    single: bool = True,
    db_path: Optional[str] = None,
    scan_delay: Optional[float] = None, debug: bool = False,
    image_only: bool = False,
    video_only: bool = False,
    since_date=None,
    until_date=None,
) -> None:
    async def resolve(client: XClient) -> FeedSpec:
        if me_username:
            console.print(f"[cyan]Looking up @{me_username}…[/cyan]")
            my_id, my_screen, _my_full, profile = await client.get_user_id(me_username)
        else:
            console.print("[cyan]Fetching your account info…[/cyan]")
            try:
                my_id, my_screen, _my_full, profile = await client.get_me()
            except Exception as exc:
                console.print(
                    f"[red]✗ Auto-detection failed: {exc}[/red]\n"
                    "[yellow]Tip: run with [bold]--me your_username[/bold] to skip auto-detection[/yellow]"
                )
                raise SystemExit(1)
        console.print(f"[green]✓ Account: @{my_screen} (ID: {my_id})[/green]")
        return FeedSpec(
            target_id=my_id,
            feed_mode="likes",
            dl_mode="likes",
            folder_name="",
            status_verb="likes",
            iterate=lambda **kw: client.iter_likes(my_id, **kw),
            author_screen_name=my_screen,
            author_full_name=_my_full,
            profile=profile,
        )


    await run_feed(
        output_override=output_override, limit=limit, full=full,
        single=single, db_path=db_path,
        scan_delay=scan_delay, debug=debug,
        image_only=image_only, video_only=video_only,
        since_date=since_date, until_date=until_date,
        resolve=resolve,
    )
