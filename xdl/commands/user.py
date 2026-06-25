"""'user' command — download images/GIFs from a target user's tweets."""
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
@click.option("--output", default=None, help="Override output directory")
@click.option(
    "--limit", default=0, type=int,
    help="Stop after scanning this many tweets (0 = all)"
)
@click.option(
    "--full", is_flag=True, default=False,
    help="Ignore incremental history and re-scan all tweets"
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
@click.option("--media-only", "media_only", is_flag=True, default=False,
              help="Use the UserMedia endpoint (Media tab only, no text-only tweets)")
@click.option("--image-only", "image_only", is_flag=True, default=False,
              help="Download only images and GIFs (skip videos)")
@click.option("--video-only", "video_only", is_flag=True, default=False,
              help="Download only videos (skip images/GIFs)")
@click.option("--since", "since", default=None, metavar="DATE",
              help="Only download tweets on or after DATE (YYYY-MM-DD)")
@click.option("--until", "until", default=None, metavar="DATE",
              help="Only download tweets on or before DATE (YYYY-MM-DD)")
@click.option(
    "--no-retweets", "no_retweets", is_flag=True, default=False,
    help="Skip media from retweeted tweets (the UserMedia endpoint already excludes retweets)",
)
@click.option(
    "--no-quotes", "no_quotes", is_flag=True, default=False,
    help="Skip media from quoted tweets",
)
def cmd_user(
    username: str, output: Optional[str], limit: int, full: bool,
    single: bool, db: Optional[str],
    scan_delay: Optional[float], debug: bool, media_only: bool,
    image_only: bool, video_only: bool,
    since: Optional[str], until: Optional[str],
    no_retweets: bool, no_quotes: bool,
) -> None:
    """Download images/GIFs from USERNAME's tweets.

    Files are saved to a single .db file (--db required).

    On subsequent runs only new tweets are fetched (incremental mode).
    Use --full to force a complete re-scan.
    Use --media-only to query the Media tab endpoint instead of the full timeline.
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
        user_id, screen_name, full_name = await client.get_user_id(username)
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
        )

    await run_feed(
        output_override=output_override, limit=limit, full=full,
        single=single, db_path=db_path,
        scan_delay=scan_delay, debug=debug,
        image_only=image_only, video_only=video_only,
        since_date=since_date, until_date=until_date,
        resolve=resolve,
    )
