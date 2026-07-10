"""'refresh-tweets' 命令 — 刷新数据库中已有推文元数据。

从 X 重新获取每条推文当前内容，并更新 `tweets` 表中的 text / created_at。
支持仅回填缺失内容，或强制覆盖已有内容。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

import click
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from .._helpers import _validated_config, console
from ..auth import build_headers
from ..client import XClient


@click.command("refresh-tweets")
@click.argument("db_path", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--update-existing", is_flag=True, default=False,
    help="覆盖已存在的推文文本（默认只回填缺失内容）",
)
@click.option(
    "--limit", default=0, type=int,
    help="最多处理多少条推文（0 = 全部）",
)
@click.option(
    "--concurrency", default=3, type=int,
    help="并发 API 请求数（默认 3）",
)
@click.option(
    "--delay", default=0.5, type=float,
    help="每条推文请求间隔秒数（默认 0.5）",
)
@click.option("--proxy", default=None, help="代理 URL")
def cmd_refresh_tweets(
    db_path: str,
    update_existing: bool,
    limit: int,
    concurrency: int,
    delay: float,
    proxy: Optional[str],
) -> None:
    """刷新 SQLite DB 中已有推文的元数据（text / created_at）。"""
    asyncio.run(
        _run_refresh_tweets(db_path, update_existing, limit, concurrency, delay, proxy)
    )


async def _run_refresh_tweets(
    db_path: str,
    update_existing: bool,
    limit: int,
    concurrency: int,
    delay: float,
    proxy_override: Optional[str],
) -> None:
    cfg = _validated_config()
    headers = build_headers(cfg["auth_token"], cfg["ct0"], cfg["bearer_token"])
    proxy = proxy_override or cfg.get("proxy") or None

    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    store = SQLiteStore(db)

    try:
        tweet_rows = store.list_tweet_ids()
        if not tweet_rows:
            console.print("[yellow]数据库中没有推文记录。")
            return

        if not update_existing:
            # Filter out tweets that already have text.
            tweet_rows = [r for r in tweet_rows if not r.get("has_text")]
            if not tweet_rows:
                console.print("[green]所有推文已有文本，无需回填。")
                return

        if limit > 0:
            tweet_rows = tweet_rows[:limit]

        total = len(tweet_rows)
        console.print(f"[cyan]开始刷新 {total} 条推文元数据…")
        if update_existing:
            console.print("[dim]模式：覆盖已存在的推文文本[/dim]")
        else:
            console.print("[dim]模式：仅回填缺失的推文文本[/dim]")

        updated = 0
        skipped = 0
        failed = 0
        sem = asyncio.Semaphore(concurrency)

        async def _fetch_one(client: XClient, row: dict) -> None:
            nonlocal updated, skipped, failed
            async with sem:
                tweet_id = row["tweet_id"]
                user_id = row["user_id"]
                try:
                    result = await client.fetch_tweet(tweet_id)
                    if result is None:
                        failed += 1
                        return
                    legacy = result.get("legacy", {})
                    text = legacy.get("full_text", "")
                    created_at = legacy.get("created_at", "")
                    if not text and not created_at:
                        skipped += 1
                        return
                    store.upsert_tweet(
                        tweet_id,
                        user_id,
                        text=text,
                        created_at=created_at,
                        update_existing=update_existing,
                    )
                    updated += 1
                except Exception:
                    failed += 1
                finally:
                    if delay > 0:
                        await asyncio.sleep(delay)

        async with XClient(headers, cfg["query_ids"], proxy=proxy) as client:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TaskProgressColumn(),
                TimeElapsedColumn(),
                console=console,
            ) as progress:
                task = progress.add_task("刷新推文…", total=total)
                tasks = []
                for row in tweet_rows:
                    t = asyncio.create_task(_fetch_one(client, row))
                    t.add_done_callback(lambda _: progress.advance(task))
                    tasks.append(t)
                await asyncio.gather(*tasks)

        console.print(
            f"[green]✓ 完成：[/green] {updated} 更新，{skipped} 跳过，{failed} 失败"
        )
    finally:
        store.close_all()
