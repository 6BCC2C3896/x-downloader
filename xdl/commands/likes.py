"""'likes' command — download images/GIFs from liked tweets."""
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
@click.option("--output", default=None, help="Override output directory")
@click.option(
    "--limit", default=0, type=int,
    help="Stop after scanning this many liked tweets (0 = all)"
)
@click.option(
    "--full", is_flag=True, default=False,
    help="Ignore incremental history and re-scan all liked tweets"
)
@click.option(
    "--me", default=None,
    help="Your X username (skips auto-detection if get_me fails)"
)
@click.option(
    "--folder", is_flag=True, default=False,
    help="Use folder storage instead of single SQLite .db file"
)
@click.option(
    "--single", is_flag=True, default=True,
    help="Store everything in a single SQLite .db file (default)"
)
@click.option(
    "--db", required=True,
    help="Path to .db file (required)"
)
@click.option(
    "--scan-delay", default=None, type=float,
    help="Seconds between API pages (default 1.0; 0 = no delay)"
)
@click.option("--debug", is_flag=True, default=False, help="Print each API page fetch/response")
@click.option("--image-only", "image_only", is_flag=True, default=False,
              help="Download only images and GIFs (skip videos)")
@click.option("--video-only", "video_only", is_flag=True, default=False,
              help="Download only videos (skip images/GIFs)")
@click.option("--since", "since", default=None, metavar="DATE",
              help="Only download tweets on or after DATE (YYYY-MM-DD)")
@click.option("--until", "until", default=None, metavar="DATE",
              help="Only download tweets on or before DATE (YYYY-MM-DD)")
def cmd_likes(
    output: Optional[str], limit: int, full: bool, me: Optional[str],
    folder: bool, single: bool, db: Optional[str],
    scan_delay: Optional[float], debug: bool,
    image_only: bool, video_only: bool,
    since: Optional[str], until: Optional[str],
) -> None:
    """Download images/GIFs from your liked tweets.

    Files are organised by original author: OUTPUT_DIR/{author_id}/  (--folder mode)
    or stored in a single .db file  (default / --single).

    On subsequent runs only new likes are fetched (incremental mode).
    Use --full to force a complete re-scan.
    If auto-detection fails, provide your username with --me yourname.
    """
    try:
        _check_media_filter(image_only, video_only)
        since_date = _parse_date_option(since) if since else None
        until_date = _parse_date_option(until) if until else None
        storage_mode = "folder" if folder else None
        asyncio.run(_run_likes(output, limit, full, me, storage_mode, single, db, scan_delay, debug, image_only, video_only, since_date, until_date))
    except RuntimeError as exc:
        console.print(f"\n[bold red]Error:[/bold red] {exc}")
        raise SystemExit(1)


async def _run_likes(
    output_override: Optional[str], limit: int, full: bool,
    me_username: Optional[str] = None,
    storage_mode: Optional[str] = None, single: bool = True,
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
            my_id, my_screen, _my_full = await client.get_user_id(me_username)
        else:
            console.print("[cyan]Fetching your account info…[/cyan]")
            try:
                my_id, my_screen, _my_full = await client.get_me()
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
        )

    await run_feed(
        output_override=output_override, limit=limit, full=full,
        storage_mode=storage_mode, single=single, db_path=db_path,
        scan_delay=scan_delay, debug=debug,
        image_only=image_only, video_only=video_only,
        since_date=since_date, until_date=until_date,
        resolve=resolve,
    )
