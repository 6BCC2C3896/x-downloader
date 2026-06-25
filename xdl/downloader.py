"""Async concurrent media downloader with folder organization."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import TYPE_CHECKING

import aiofiles
import httpx
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from .db import DownloadDB
from .media_parser import MediaItem

if TYPE_CHECKING:
    from .store import SQLiteStore

console = Console(legacy_windows=False)

# Headers that belong to the X API session — strip before hitting CDN
_STRIP_HEADERS: frozenset[str] = frozenset({
    "authorization", "x-csrf-token", "x-twitter-active-user",
    "x-twitter-auth-type", "x-twitter-client-language",
    "content-type", "cookie",
})


def make_cdn_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return a copy of *headers* without X API session fields."""
    return {k: v for k, v in headers.items() if k.lower() not in _STRIP_HEADERS}


def _dest_folder(item: MediaItem, output_dir: Path, mode: str, folder_name: str) -> Path:
    if mode == "likes":
        return output_dir / f"{item.author_full_name}_{item.author_screen_name}_{item.author_id}"
    return output_dir / (folder_name or item.author_id)


async def fetch_bytes(item: MediaItem, http: httpx.AsyncClient, *, retries: int = 3) -> bytes | None:
    """Fetch the raw bytes for a single MediaItem, with exponential-backoff retry.

    Uses HTTP streaming (``http.stream``) with chunked reads so large videos
    don't get fully buffered inside httpx *and* in the returned bytes — only
    one copy is held at a time.  Retries on HTTP 429/5xx and transient
    network/timeout errors.  Returns None on failure.
    """
    _RETRIABLE_STATUS = frozenset({429, 500, 502, 503, 504})
    last_exc: Exception | None = None

    for attempt in range(retries + 1):
        try:
            chunks: list[bytes] = []
            async with http.stream("GET", item.url) as resp:
                resp.raise_for_status()
                async for chunk in resp.aiter_bytes():
                    chunks.append(chunk)
            return b"".join(chunks)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if attempt < retries and code in _RETRIABLE_STATUS:
                wait = _parse_retry_after(exc.response.headers.get("Retry-After", ""))
                last_exc = exc
                await asyncio.sleep(wait)
                continue
            console.print(f"[red]✗ {item.filename}: HTTP {code}[/red]")
            return None
        except (httpx.TimeoutException, httpx.NetworkError, httpx.TransportError) as exc:
            if attempt < retries:
                last_exc = exc
                await asyncio.sleep(2 ** attempt)
                continue
            console.print(f"[red]✗ {item.filename}: {exc}[/red]")
            return None
        except Exception as exc:
            console.print(f"[red]✗ {item.filename}: {exc}[/red]")
            return None

    # Exhausted retries via the transient-error path
    console.print(f"[red]✗ {item.filename}: {last_exc}[/red]")
    return None


async def fetch_to_file(
    item: MediaItem, http: httpx.AsyncClient, dest: Path, *, retries: int = 3,
) -> int | None:
    """Stream-download *item* directly to *dest* without holding the full body in memory.

    Returns the number of bytes written, or None on failure.  Suitable for
    large videos where loading the entire response into RAM is undesirable.
    """
    _RETRIABLE_STATUS = frozenset({429, 500, 502, 503, 504})
    last_exc: Exception | None = None

    for attempt in range(retries + 1):
        try:
            written = 0
            async with http.stream("GET", item.url) as resp:
                resp.raise_for_status()
                async with aiofiles.open(dest, "wb") as f:
                    async for chunk in resp.aiter_bytes():
                        await f.write(chunk)
                        written += len(chunk)
            return written
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if attempt < retries and code in _RETRIABLE_STATUS:
                wait = _parse_retry_after(exc.response.headers.get("Retry-After", ""))
                last_exc = exc
                await asyncio.sleep(wait)
                continue
            console.print(f"[red]✗ {item.filename}: HTTP {code}[/red]")
            return None
        except (httpx.TimeoutException, httpx.NetworkError, httpx.TransportError) as exc:
            if attempt < retries:
                last_exc = exc
                await asyncio.sleep(2 ** attempt)
                continue
            console.print(f"[red]✗ {item.filename}: {exc}[/red]")
            return None
        except Exception as exc:
            console.print(f"[red]✗ {item.filename}: {exc}[/red]")
            return None

    console.print(f"[red]✗ {item.filename}: {last_exc}[/red]")
    return None


def _parse_retry_after(value: str) -> float:
    """Parse a ``Retry-After`` header value into seconds.

    Supports both integer-seconds (``"120"``) and HTTP-date format
    (``"Wed, 21 Oct 2025 07:28:00 GMT"``) per RFC 7231.
    """
    if not value:
        return 2.0
    value = value.strip()
    if value.isdigit():
        return float(value)
    # Try HTTP-date format
    from email.utils import parsedate_to_datetime
    from datetime import datetime, timezone
    try:
        dt = parsedate_to_datetime(value)
        if dt is not None:
            now = datetime.now(timezone.utc)
            return max(0.0, (dt - now).total_seconds())
    except (TypeError, ValueError):
        pass
    return 2.0


async def _generate_thumb(store: "SQLiteStore", item: MediaItem, data: bytes) -> bool:
    """Generate a thumbnail for *item* and persist it to *store*.

    CPU-bound work (ffmpeg / Pillow) runs in a thread pool so the event loop
    is not blocked.  Returns True on success, False otherwise.
    """
    from .thumb import extract_frame, resize_image

    try:
        if item.media_type in ("video", "animated_gif"):
            jpeg = await asyncio.to_thread(extract_frame, data)
        elif item.media_type == "photo":
            jpeg = await asyncio.to_thread(resize_image, data)
        else:
            return False
        if jpeg:
            store.save_thumb(item.author_id, item.filename, jpeg)
            return True
    except Exception:
        pass
    return False


async def download_one(
    item: MediaItem,
    http: httpx.AsyncClient,
    output_dir: Path | None,
    db: DownloadDB,
    semaphore: asyncio.Semaphore,
    mode: str,
    folder_name: str,
    store: "SQLiteStore | None" = None,
) -> tuple[bool, bool, bool]:
    """Download a single MediaItem.

    Returns (downloaded, skipped, thumb_generated).

    For folder mode, the file is written to ``<filename>.part`` and
    atomically renamed on completion, so an interrupted (Ctrl+C) run never
    leaves a half-written file that would be mistaken for a complete one on
    resume. SQLite mode is already atomic (single INSERT), so no ``.part``
    is needed there.
    """
    if store is not None:
        if store.is_done(item.tweet_id, item.filename):
            return False, True, False
    elif db.is_done(item.tweet_id, item.filename):
        return False, True, False

    if store is None:
        assert output_dir is not None
        folder = _dest_folder(item, output_dir, mode, folder_name)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / item.filename
        if dest.exists():
            db.mark_done(item.tweet_id, item.author_id, item.filename, item.media_type)
            return False, True, False
        # Clean up any stale .part file from a previous interrupted attempt
        part = dest.with_suffix(dest.suffix + ".part")
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass

    data: bytes | None = None
    async with semaphore:
        if store is not None:
            # SQLite mode: need full bytes for BLOB insert (streamed via
            # http.stream + aiter_bytes to avoid resp.content double-buffering)
            data = await fetch_bytes(item, http)
            if data is None:
                return False, False, False
            store.save(item, data)
        else:
            # Folder mode: stream directly to .part file — large videos never
            # touch RAM beyond a single chunk (~64 KB) at a time.
            assert output_dir is not None
            folder = _dest_folder(item, output_dir, mode, folder_name)
            dest = folder / item.filename
            part = dest.with_suffix(dest.suffix + ".part")
            written = await fetch_to_file(item, http, part)
            if written is None:
                return False, False, False
            os.replace(part, dest)
            db.mark_done(item.tweet_id, item.author_id, item.filename, item.media_type)

    # Auto-generate thumbnail when saving to the SQLite store.
    # Runs outside the semaphore so it doesn't throttle concurrent downloads.
    if store is not None and data is not None:
        thumb_ok = await _generate_thumb(store, item, data)

        # Compute SHA-256 + dHash for duplicate detection.
        # SHA-256 is fast enough to run on the event loop (~200 MB/s).
        # dHash uses Pillow (~1ms) — offload to a thread.
        try:
            from .phash import compute_sha256, compute_dhash
            sha = compute_sha256(data)
            dh = None
            if item.media_type == "photo":
                dh = await asyncio.to_thread(compute_dhash, data)
            mid = store.get_media_id(item.author_id, item.filename)
            if mid is not None:
                store.update_media_hashes(mid, sha, dh)
        except Exception:
            pass

        # Auto-compute CLIP embedding for non-video files when vector_mode is enabled.
        # encode_image runs CPU-bound CLIP inference — offload to a thread so the
        # event loop and other downloads are not blocked.
        if item.media_type != "video":
            try:
                from ._helpers import _validated_config
                if _validated_config().get("vector_mode"):
                    from .clip_encoder import encode_image, MODEL_NAME
                    emb = await asyncio.to_thread(encode_image, data)
                    if emb:
                        dim = len(emb) // 4
                        store.save_embedding(
                            item.author_id, item.filename, emb, dim=dim, model=MODEL_NAME
                        )
            except Exception:
                pass
        return True, False, thumb_ok

    return True, False, False


async def drain_download_tasks(tasks: list[asyncio.Task]) -> tuple[int, int]:
    """
    Await any not-yet-done tasks from *tasks* with a Rich progress bar.

    Returns (downloaded_count, skipped_count) aggregated over ALL tasks.
    """
    pending = [t for t in tasks if not t.done()]
    total = len(tasks)

    # Tally already-finished tasks before showing the progress bar
    downloaded = skipped = thumbs = 0
    for t in tasks:
        if t.done() and not t.cancelled():
            try:
                ok, skip, thumb = t.result()
                if ok:
                    downloaded += 1
                elif skip:
                    skipped += 1
                if thumb:
                    thumbs += 1
            except Exception:
                pass

    def _desc() -> str:
        d = f"Downloading… [green]{downloaded}↓[/green]"
        if thumbs:
            d += f"  [blue]{thumbs}🖼[/blue]"
        if skipped:
            d += f"  [dim]{skipped} skipped[/dim]"
        return d

    if pending:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            prog_id = progress.add_task(_desc(), total=total)
            # Advance past already-finished tasks
            progress.advance(prog_id, total - len(pending))
            for fut in asyncio.as_completed(pending):
                try:
                    ok, skip, thumb = await fut
                    if ok:
                        downloaded += 1
                    elif skip:
                        skipped += 1
                    if thumb:
                        thumbs += 1
                except Exception:
                    pass
                progress.update(prog_id, advance=1, description=_desc())

    return downloaded, skipped


async def download_all(
    items: list[MediaItem],
    output_dir: Path | None,
    headers: dict[str, str],
    db: DownloadDB,
    *,
    concurrency: int = 5,
    mode: str = "user",
    folder_name: str = "",
    proxy: str | None = None,
    store: "SQLiteStore | None" = None,
) -> tuple[int, int]:
    """
    Download all *items* concurrently.

    *store*: if provided, save media as BLOBs into the SQLite store instead of
    writing to *output_dir*.  *output_dir* may be None when using a store.

    Returns (downloaded_count, skipped_count).

    Uses a bounded producer/consumer pattern (N workers pulling from a queue)
    rather than creating one asyncio task per item up front — for a 10k-item
    scan this avoids materialising 10k coroutines simultaneously.
    """
    if not items:
        return 0, 0

    semaphore = asyncio.Semaphore(concurrency)
    downloaded = skipped = thumbs = 0
    # Bounded queue: at most 2× concurrency items buffered as tasks, so memory
    # stays flat regardless of total item count.
    queue: asyncio.Queue[MediaItem | None] = asyncio.Queue(maxsize=concurrency * 2)

    async with httpx.AsyncClient(
        headers=make_cdn_headers(headers), follow_redirects=True, timeout=60.0, proxy=proxy
    ) as http:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task_id = progress.add_task("Downloading…", total=len(items))

            def _desc() -> str:
                d = f"Downloading… [green]{downloaded}↓[/green]"
                if thumbs:
                    d += f"  [blue]{thumbs}🖼[/blue]"
                if skipped:
                    d += f"  [dim]{skipped} skipped[/dim]"
                return d

            async def worker() -> None:
                nonlocal downloaded, skipped, thumbs
                while True:
                    item = await queue.get()
                    if item is None:
                        queue.task_done()
                        return
                    try:
                        ok, skip, thumb = await download_one(
                            item, http, output_dir, db, semaphore, mode, folder_name, store
                        )
                        if ok:
                            downloaded += 1
                        elif skip:
                            skipped += 1
                        if thumb:
                            thumbs += 1
                        progress.update(task_id, advance=1, description=_desc())
                    finally:
                        queue.task_done()

            workers = [asyncio.create_task(worker()) for _ in range(concurrency)]

            for item in items:
                await queue.put(item)
            # Sentinel: one None per worker signals shutdown
            for _ in range(concurrency):
                await queue.put(None)

            await asyncio.gather(*workers)

    return downloaded, skipped

