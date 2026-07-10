"""'user' 命令 — 下载指定用户推文中的图片/GIF/视频。"""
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
from ..media_parser import _safe_name as _sfn
from ._feed import FeedSpec, run_feed


@click.command("user")
@click.argument("username")
@click.option("--output", default=None, help="覆盖默认输出目录")
@click.option(
    "--limit", default=0, type=int,
    help="扫描这么多推文后停止（0 = 全部）"
)
@click.option(
    "--full", is_flag=True, default=False,
    help="忽略增量历史，重新扫描全部推文"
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
@click.option("--media-only", "media_only", is_flag=True, default=False,
              help="使用 UserMedia 端点（仅媒体标签页，不含纯文本推文）")
@click.option("--image-only", "image_only", is_flag=True, default=False,
              help="仅下载图片和 GIF（跳过视频）")
@click.option("--video-only", "video_only", is_flag=True, default=False,
              help="仅下载视频（跳过图片/GIF）")
@click.option("--since", "since", default=None, metavar="DATE",
              help="仅下载 DATE 及之后的推文（YYYY-MM-DD）")
@click.option("--until", "until", default=None, metavar="DATE",
              help="仅下载 DATE 及之前的推文（YYYY-MM-DD）")
@click.option(
    "--no-retweets", "no_retweets", is_flag=True, default=False,
    help="跳过转推推文中的媒体（UserMedia 端点已默认排除转推）",
)
@click.option(
    "--no-quotes", "no_quotes", is_flag=True, default=False,
    help="跳过引用推文中的媒体",
)
def cmd_user(
    username: str, output: Optional[str], limit: int, full: bool,
    single: bool, db: Optional[str],
    scan_delay: Optional[float], debug: bool, media_only: bool,
    image_only: bool, video_only: bool,
    since: Optional[str], until: Optional[str],
    no_retweets: bool, no_quotes: bool,
) -> None:
    """下载 USERNAME 推文中的图片/GIF/视频。

    文件保存到单个 .db 文件（--db 必填）。

    后续运行默认只拉取新增推文（增量模式）。
    使用 --full 强制完整重新扫描。
    使用 --media-only 改为查询“媒体”标签页端点。
    """
    try:
        _check_media_filter(image_only, video_only)
        since_date = _parse_date_option(since) if since else None
        until_date = _parse_date_option(until) if until else None
        include_retweets = not no_retweets
        include_quotes = not no_quotes
        asyncio.run(_run_user(username, output, limit, full, single, db, scan_delay, debug, media_only, image_only, video_only, since_date, until_date, include_retweets, include_quotes))
    except RuntimeError as exc:
        console.print(f"\n[bold red]Error:[/bold red] {exc}")
        raise SystemExit(1)


async def _run_user(
    username: str, output_override: Optional[str], limit: int, full: bool,
    single: bool = True,
    db_path: Optional[str] = None,
    scan_delay: Optional[float] = None, debug: bool = False,
    media_only: bool = False,
    image_only: bool = False,
    video_only: bool = False,
    since_date=None,
    until_date=None,
    include_retweets: bool = True,
    include_quotes: bool = True,
) -> None:
    async def resolve(client: XClient) -> FeedSpec:
        console.print(f"[cyan]Looking up @{username}…[/cyan]")
        user_id, screen_name, full_name, profile = await client.get_user_id(username)
        console.print(f"[green]✓ Found: @{screen_name} — {full_name} (ID: {user_id})[/green]")
        user_folder = f"{_sfn(full_name)}_{screen_name}_{user_id}"
        feed_mode = "user_media" if media_only else "user"
        _it = client.iter_user_media if media_only else client.iter_user_tweets
        return FeedSpec(
            target_id=user_id,
            feed_mode=feed_mode,
            dl_mode="user",
            folder_name=user_folder,
            status_verb="tweets",
            iterate=lambda **kw: _it(user_id, **kw),
            include_retweets=include_retweets,
            include_quotes=include_quotes,
            author_screen_name=screen_name,
            author_full_name=full_name,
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
