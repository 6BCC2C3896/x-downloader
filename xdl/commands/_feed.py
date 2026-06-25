"""Shared incremental scan-and-download driver for the ``user`` and ``likes`` commands.

Both commands share ~90% of their logic: config/credential setup, storage-mode
resolution, resume-from-pending, incremental cursor handling, the scanning loop
with a live status spinner, interrupt handling, and the final download/drain.

The only per-command differences are captured in :class:`FeedSpec`, produced by
a caller-supplied async ``resolve(client)`` callback (which performs the
account/user lookup using the live :class:`XClient`).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Optional

import httpx
from rich.status import Status

from .._helpers import (
    KVStore,
    _CURSOR_KEY,
    _NEWEST_KEY,
    _PENDING_KEY,
    _filter_media,
    _load_pending,
    _parse_twitter_date,
    _print_done,
    _print_summary,
    _save_pending,
    _validated_config,
    console,
)
from ..auth import build_headers
from ..client import XClient
from ..db import DownloadDB
from ..downloader import download_all, download_one, drain_download_tasks, make_cdn_headers
from ..gallery import generate_gallery
from ..media_parser import extract_media


@dataclass
class FeedSpec:
    """Describes the per-command bits of a feed scan.

    *target_id*    — the user/account id used for state keys and the iterator.
    *feed_mode*    — state-key namespace: ``"user"`` / ``"user_media"`` / ``"likes"``.
    *dl_mode*      — download mode passed to ``download_one`` / ``download_all``.
    *folder_name*  — output subfolder (``""`` for likes, which groups by author).
    *status_verb*  — noun in the ``Scanning {verb}…`` spinner label.
    *iterate*      — bound async iterator accepting
                     ``start_cursor``, ``on_cursor``, ``page_delay``, ``verbose``.
    *include_retweets* / *include_quotes* — forwarded to :func:`extract_media`
                     so retweets/quotes are (by default) no longer silently dropped.
    """

    target_id: str
    feed_mode: str
    dl_mode: str
    folder_name: str
    status_verb: str
    iterate: Callable[..., object]
    include_retweets: bool = True
    include_quotes: bool = True


async def run_feed(
    *,
    output_override: Optional[str],
    limit: int,
    full: bool,
    single: bool,
    db_path: Optional[str],
    scan_delay: Optional[float],
    debug: bool,
    image_only: bool,
    video_only: bool,
    since_date=None,
    until_date=None,
    resolve: Callable[[XClient], Awaitable[FeedSpec]],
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
        db: KVStore = store
    else:
        output_dir = Path(output_override or cfg["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)
        db = DownloadDB(output_dir / ".x-dl-history.db")

    try:
        await _run_feed_inner(
            cfg=cfg, headers=headers, store=store, db=db, output_dir=output_dir,
            limit=limit, full=full, scan_delay=scan_delay, debug=debug,
            image_only=image_only, video_only=video_only,
            since_date=since_date, until_date=until_date,
            resolve=resolve,
        )
    finally:
        if store is not None:
            store.close_all()


async def _run_feed_inner(
    *,
    cfg: dict,
    headers: dict[str, str],
    store,
    db: KVStore,
    output_dir,
    limit: int,
    full: bool,
    scan_delay: Optional[float],
    debug: bool,
    image_only: bool,
    video_only: bool,
    since_date,
    until_date,
    resolve: Callable[[XClient], Awaitable[FeedSpec]],
) -> None:
    proxy = cfg.get("proxy") or None
    page_delay = scan_delay if scan_delay is not None else float(cfg.get("scan_delay", 1.0))

    async with XClient(headers, cfg["query_ids"], proxy=proxy) as client:
        spec = await resolve(client)

        cursor_key = _CURSOR_KEY.format(mode=spec.feed_mode, target_id=spec.target_id)
        newest_key = _NEWEST_KEY.format(mode=spec.feed_mode, target_id=spec.target_id)
        pending_key = _PENDING_KEY.format(mode=spec.feed_mode, target_id=spec.target_id)

        # --- Resume: check for saved pending items from an interrupted run ---
        all_media, resumed = _load_pending(db, pending_key)
        if resumed:
            all_media = _filter_media(all_media, image_only, video_only)
            console.print(
                f"[yellow]↩ Resuming interrupted session "
                f"({len(all_media)} pending items).[/yellow]"
            )

        if not resumed:
            # --- Incremental: start from saved cursor / stop at known tweet ---
            start_cursor = None if full else db.get(cursor_key)
            stop_tweet_id = None if full else db.get(newest_key)

            if start_cursor:
                console.print(
                    "[yellow]↩ Resuming API pagination from saved cursor.[/yellow]"
                )
            if stop_tweet_id:
                console.print(
                    f"[cyan]ℹ Incremental mode: will stop at tweet {stop_tweet_id}[/cyan]"
                )

            all_media = []
            newest_tweet: str | None = None
            scanned = 0
            with_media = 0
            photos_found = 0
            gifs_found = 0
            videos_found = 0
            stopped_early = False
            download_tasks: list[asyncio.Task] = []

            cdn_sem = asyncio.Semaphore(cfg["concurrency"])
            async with httpx.AsyncClient(
                headers=make_cdn_headers(headers),
                follow_redirects=True, timeout=60.0, proxy=proxy,
            ) as cdn:
                _upd_task: asyncio.Task | None = None
                try:
                    def _save_cursor(cursor: str) -> None:
                        db.set(cursor_key, cursor)

                    with Status(f"[cyan]Scanning {spec.status_verb}…[/cyan]", console=console) as status:
                        async def _status_upd() -> None:
                            while True:
                                try:
                                    done = [t for t in download_tasks if t.done() and not t.cancelled()]
                                    _dl = _sk = _fail = 0
                                    for _t in done:
                                        try:
                                            _ok, _skip = _t.result()
                                            if _ok: _dl += 1
                                            elif _skip: _sk += 1
                                            else: _fail += 1
                                        except Exception:
                                            _fail += 1
                                    _suffix = ""
                                    if _dl or _sk or _fail:
                                        _suffix = f" | [green]{_dl}↓[/green]"
                                        if _sk: _suffix += f" [dim]{_sk} skip[/dim]"
                                        if _fail: _suffix += f" [red]{_fail} fail[/red]"
                                    status.update(
                                        f"[cyan]Scanning {spec.status_verb}…[/cyan] "
                                        f"{scanned} scanned · {with_media} w/ media | {photos_found} photos | {gifs_found} GIFs | {videos_found} videos"
                                        + _suffix
                                    )
                                    await asyncio.sleep(0.5)
                                except asyncio.CancelledError:
                                    return

                        _upd_task = asyncio.create_task(_status_upd())
                        async for tweet in spec.iterate(
                            start_cursor=start_cursor, on_cursor=_save_cursor,
                            page_delay=page_delay, verbose=debug,
                        ):
                            tweet_id = tweet.get("legacy", {}).get("id_str", "")
                            if newest_tweet is None and tweet_id:
                                newest_tweet = tweet_id

                            if stop_tweet_id and tweet_id == stop_tweet_id:
                                console.print(
                                    "[cyan]ℹ Reached previously downloaded tweets — stopping.[/cyan]"
                                )
                                stopped_early = True
                                break

                            # Date range filtering
                            if since_date or until_date:
                                tweet_date = _parse_twitter_date(
                                    tweet.get("legacy", {}).get("created_at", "")
                                )
                                if tweet_date is None:
                                    scanned += 1
                                    continue  # skip tweets with unparseable dates
                                if until_date and tweet_date > until_date:
                                    scanned += 1
                                    continue  # too new, skip but keep scanning
                                if since_date and tweet_date < since_date:
                                    break  # too old, stop (normal completion, cursor cleared)

                            new_items = extract_media(
                                tweet,
                                include_retweets=spec.include_retweets,
                                include_quotes=spec.include_quotes,
                            )
                            new_items = _filter_media(new_items, image_only, video_only)
                            all_media.extend(new_items)
                            for item in new_items:
                                t = asyncio.create_task(
                                    download_one(item, cdn, output_dir, db, cdn_sem, spec.dl_mode, spec.folder_name, store)
                                )
                                download_tasks.append(t)
                            scanned += 1
                            if new_items:
                                with_media += 1
                            photos_found += sum(1 for m in new_items if m.media_type == "photo")
                            gifs_found += sum(1 for m in new_items if m.media_type == "animated_gif")
                            videos_found += sum(1 for m in new_items if m.media_type == "video")
                            if limit and scanned >= limit:
                                break

                except KeyboardInterrupt:
                    if _upd_task:
                        _upd_task.cancel()
                    console.print("\n[yellow]⚠ Interrupted. Saving progress…[/yellow]")
                    for t in download_tasks:
                        t.cancel()
                    await asyncio.gather(*download_tasks, return_exceptions=True)
                    _save_pending(db, pending_key, all_media)
                    raise SystemExit(0)

                if _upd_task:
                    _upd_task.cancel()
                    await asyncio.gather(_upd_task, return_exceptions=True)

                # Save newest tweet ID for next incremental run
                if newest_tweet:
                    db.set(newest_key, newest_tweet)

                # Clear cursor only on complete (non-interrupted) fetch
                if not stopped_early:
                    db.delete(cursor_key)

                _print_summary(scanned, all_media, with_media=with_media)
                _save_pending(db, pending_key, all_media)

                # Drain any remaining download tasks with a progress bar
                downloaded, skipped = await drain_download_tasks(download_tasks)

            db.delete(pending_key)
            if store is None:
                _print_done(downloaded, skipped, output_dir / spec.folder_name)
                generate_gallery(output_dir)
            else:
                _print_done(downloaded, skipped, None)
            return

    # Resumed path: use batch download (DB deduplication skips already-done files)
    downloaded, skipped = await download_all(
        all_media, output_dir, headers, db,
        concurrency=cfg["concurrency"],
        mode=spec.dl_mode,
        folder_name=spec.folder_name,
        proxy=proxy,
        store=store,
    )
    db.delete(pending_key)
    if store is None:
        _print_done(downloaded, skipped, output_dir / spec.folder_name)
        generate_gallery(output_dir)
    else:
        _print_done(downloaded, skipped, None)
