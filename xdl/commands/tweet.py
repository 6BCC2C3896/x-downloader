"""'tweet' 命令 — 按推文 ID 或 URL 下载单条/多条推文的媒体。"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Optional

import click

from .._helpers import _check_media_filter, _filter_media, _print_done, _validated_config, console
from ..auth import build_headers
from ..client import XClient
from ..db import DownloadDB
from ..downloader import download_all
from ..gallery import generate_gallery
from ..media_parser import MediaItem, extract_media
from ..media_parser import _safe_name as _sfn


def _parse_tweet_id(value: str) -> str:
    """从 URL 中提取数字推文 ID，或直接返回原始 ID。"""
    m = re.search(r'/status/(\d+)', value)
    if m:
        return m.group(1)
    if re.fullmatch(r'\d+', value.strip()):
        return value.strip()
    raise click.BadParameter(
        f"无法从 {value!r} 解析推文 ID。"
        "请输入纯数字 ID 或类似 https://x.com/user/status/1234567890 的 URL"
    )


@click.command("tweet")
@click.argument("tweet_ids_or_urls", nargs=-1, required=False)
@click.option(
    "--file", "ids_file", default=None,
    type=click.Path(exists=True, dir_okay=False),
    help="每行一个推文 ID 或 URL 的文本文件",
)
@click.option("--output", default=None, help="覆盖默认输出目录")
@click.option(
    "--single", is_flag=True, default=True,
    help="存储到单个 SQLite .db 文件（默认）",
)
@click.option("--db", required=True, help=".db 文件路径（必填）")
@click.option("--image-only", "image_only", is_flag=True, default=False,
              help="仅下载图片和 GIF（跳过视频）")
@click.option("--video-only", "video_only", is_flag=True, default=False,
              help="仅下载视频（跳过图片/GIF）")
def cmd_tweet(
    tweet_ids_or_urls: tuple[str, ...],
    ids_file: Optional[str],
    output: Optional[str],
    single: bool,
    db: Optional[str],
    image_only: bool,
    video_only: bool,
) -> None:
    """按 ID 或 URL 下载一条/多条推文的媒体。

    TWEET_IDS_OR_URLS 接受数字推文 ID 或完整 X/Twitter URL：

    \b
      xdl tweet 1234567890
      xdl tweet https://x.com/user/status/1234567890
      xdl tweet 111 222 333
      xdl tweet --file tweets.txt
    """
    _check_media_filter(image_only, video_only)

    # Collect raw values from positional args and --file
    raw: list[str] = list(tweet_ids_or_urls)
    if ids_file:
        lines = Path(ids_file).read_text(encoding="utf-8").splitlines()
        raw.extend(line.strip() for line in lines if line.strip())

    if not raw:
        console.print(
            "[bold red]错误：[/bold red] 请至少提供一个推文 ID/URL，"
            "或使用 --file <路径>。"
        )
        raise SystemExit(1)

    # Normalize first, then deduplicate (catches URL vs bare-ID duplicates)
    tweet_ids: list[str] = []
    errors: list[str] = []
    seen: set[str] = set()
    for val in raw:
        try:
            tid = _parse_tweet_id(val)
        except click.BadParameter as exc:
            errors.append(str(exc))
            continue
        if tid not in seen:
            seen.add(tid)
            tweet_ids.append(tid)

    for err in errors:
        console.print(f"[bold red]Error:[/bold red] {err}")
    if not tweet_ids:
        raise SystemExit(1)

    try:
        asyncio.run(_run_tweets(tweet_ids, output, single, db, image_only, video_only))
    except RuntimeError as exc:
        console.print(f"\n[bold red]Error:[/bold red] {exc}")
        raise SystemExit(1)


async def _run_tweets(
    tweet_ids: list[str],
    output_override: Optional[str],
    single: bool,
    db_path: Optional[str],
    image_only: bool = False,
    video_only: bool = False,
) -> None:
    cfg = _validated_config()
    headers = build_headers(cfg["auth_token"], cfg["ct0"], cfg["bearer_token"])
    eff_mode = "sqlite"  # 文件夹模式已移除

    store = None
    if eff_mode == "sqlite":
        if not db_path:
            console.print("[bold red]Error:[/bold red] --db is required in single mode.")
            raise SystemExit(1)
        from ..store import SQLiteStore
        _db_file = Path(db_path).expanduser()
        store = SQLiteStore(_db_file)
        console.print(f"[dim]SQLite mode: {_db_file}[/dim]")
        output_dir = None
        db = store
    else:
        output_dir = Path(output_override or cfg["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)
        db = DownloadDB(output_dir / ".x-dl-history.db")

    try:
        await _run_tweets_inner(
            tweet_ids=tweet_ids, cfg=cfg, headers=headers, store=store, db=db,
            output_dir=output_dir, proxy=cfg.get("proxy") or None, image_only=image_only,
            video_only=video_only, total=len(tweet_ids),
        )
    finally:
        if store is not None:
            store.close_all()


async def _run_tweets_inner(
    *,
    tweet_ids: list[str],
    cfg: dict,
    headers: dict[str, str],
    store,
    db,
    output_dir,
    proxy,
    image_only: bool,
    video_only: bool,
    total: int,
) -> None:
    all_downloaded = all_skipped = 0
    folders_created: set[str] = set()

    async with XClient(headers, cfg["query_ids"], proxy=proxy) as client:
        for i, tweet_id in enumerate(tweet_ids, 1):
            if total > 1:
                console.print(f"\n[cyan]── Tweet {i}/{total}: {tweet_id}…[/cyan]")
            else:
                console.print(f"[cyan]Fetching tweet {tweet_id}…[/cyan]")

            try:
                result = await client.fetch_tweet(tweet_id)
            except RuntimeError:
                raise  # auth errors propagate to caller
            except Exception as exc:
                console.print(f"[yellow]⚠ Tweet {tweet_id} error: {exc} — skipping.[/yellow]")
                continue

            if result is None:
                console.print(
                    f"[yellow]⚠ Tweet {tweet_id} not found "
                    "(may be deleted, private, or incorrect ID) — skipping.[/yellow]"
                )
                continue

            items: list[MediaItem] = extract_media(result)
            items = _filter_media(items, image_only, video_only)

            if not items:
                console.print(f"[yellow]No downloadable media in tweet {tweet_id}.[/yellow]")
                continue

            console.print(
                f"[green]✓ Found {len(items)} media item(s) "
                f"from @{items[0].author_screen_name}[/green]"
            )

            author = items[0]
            folder_name = (
                f"{_sfn(author.author_full_name)}_{author.author_screen_name}_{author.author_id}"
            )
            folders_created.add(folder_name)

            downloaded, skipped = await download_all(
                items,
                output_dir,
                headers,
                db,
                concurrency=cfg["concurrency"],
                mode="user",
                folder_name=folder_name,
                proxy=proxy,
                store=store,
            )
            all_downloaded += downloaded
            all_skipped += skipped

            if total == 1:
                if store is None:
                    _print_done(downloaded, skipped, output_dir / folder_name)
                else:
                    _print_done(downloaded, skipped, None)

    if total > 1:
        console.print(
            f"\n[bold green]✓ Done:[/bold green] "
            f"{all_downloaded} downloaded, {all_skipped} skipped "
            f"across {total} tweet(s)."
        )
        if store is None and output_dir:
            _print_done(all_downloaded, all_skipped, output_dir)
        elif store is None:
            pass
        else:
            _print_done(all_downloaded, all_skipped, None)

    if store is None and folders_created and output_dir:
        generate_gallery(output_dir)
