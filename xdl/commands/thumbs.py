"""'thumbs' command — pre-generate video/GIF/image thumbnails in a SQLite gallery DB."""
from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Optional

import click

from .._helpers import console
from ..config import load_config

_BATCH_SIZE = 50  # flush to DB every N thumbnails


@click.command("thumbs")
@click.argument("db", required=False, default=None)
@click.option("--force", is_flag=True, default=False, help="Regenerate thumbnails that already exist.")
@click.option("--workers", default=4, show_default=True, help="Parallel worker threads.")
@click.option("--no-images", is_flag=True, default=False, help="Skip photo thumbnails (only do video/GIF).")
def cmd_thumbs(db: Optional[str], force: bool, workers: int, no_images: bool) -> None:
    """Pre-generate video/GIF/image thumbnails in a SQLite gallery DB.

    DB defaults to the db_path in config (or output_dir/x-gallery.db).
    Thumbnails are stored back into the same .db file and served by
    ``xdl serve`` at ``/thumb/{user_id}/{filename}``.
    """
    from ..store import SQLiteStore
    from ..thumb import extract_frame, resize_image
    from rich.progress import Progress, SpinnerColumn, BarColumn, TaskProgressColumn, TextColumn, TimeElapsedColumn

    cfg = load_config()
    if db:
        db_path = Path(db).expanduser().resolve()
    else:
        db_path_str = cfg.get("db_path", "")
        if db_path_str:
            db_path = Path(db_path_str)
        else:
            output_dir = cfg.get("output_dir", "")
            db_path = Path(output_dir) / "x-gallery.db" if output_dir else None

    if not db_path or not db_path.is_file():
        console.print(
            "[red]✗ DB not found.[/red] "
            "Pass a [bold].db[/bold] file or set [bold]config --db[/bold]."
        )
        raise SystemExit(1)

    store = SQLiteStore(db_path)

    # Collect jobs: (user_id, filename, media_type)
    skip_types = {"photo"} if no_images else set()
    jobs: list[tuple[str, str, str]] = []
    for u in store.list_users():
        for m in store.list_media_with_thumbs(u["user_id"]):
            if m["media_type"] in skip_types:
                continue
            if m["media_type"] not in ("video", "animated_gif", "photo"):
                continue
            if not force and m["has_thumb"]:
                continue
            jobs.append((u["user_id"], m["filename"], m["media_type"]))

    if not jobs:
        console.print("[green]✓ All thumbnails are up-to-date.[/green]")
        return

    n_video = sum(1 for _, _, t in jobs if t in ("video", "animated_gif"))
    n_image = sum(1 for _, _, t in jobs if t == "photo")
    parts = []
    if n_video:
        parts.append(f"{n_video} 个视频/GIF")
    if n_image:
        parts.append(f"{n_image} 张图片")
    workers = max(1, workers)
    console.print(f"[cyan]需要生成缩略图：{' + '.join(parts)}，使用 {workers} 个线程…[/cyan]")

    done = failed = 0
    batch: list[tuple[str, str, bytes]] = []

    def _process(job: tuple[str, str, str]) -> tuple[str, str, bytes] | None:
        user_id, filename, media_type = job
        data = store.get_media_blob(user_id, filename)
        if not data:
            return None
        if media_type in ("video", "animated_gif"):
            jpeg = extract_frame(data)
        else:
            jpeg = resize_image(data)
        if not jpeg:
            return None
        return (user_id, filename, jpeg)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("生成缩略图", total=len(jobs))

        # Bounded in-flight window: keep at most `max_in_flight` futures alive at
        # once. Each running job loads a full media BLOB into memory (a video can
        # be 100+ MB), so capping concurrency caps peak memory at roughly
        # `max_in_flight × blob_size` instead of building one future per job for
        # the entire (possibly huge) library up front.
        max_in_flight = workers * 2
        job_iter = iter(jobs)
        fut_job: dict = {}

        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:

                def _submit_next() -> bool:
                    nxt = next(job_iter, None)
                    if nxt is None:
                        return False
                    fut_job[pool.submit(_process, nxt)] = nxt
                    return True

                for _ in range(max_in_flight):
                    if not _submit_next():
                        break

                while fut_job:
                    done_set, _pending = wait(
                        list(fut_job), return_when=FIRST_COMPLETED
                    )
                    for future in done_set:
                        _, filename, _ = fut_job.pop(future)
                        progress.update(task, description=f"[dim]{filename[:40]}[/dim]")
                        try:
                            result = future.result()
                        except Exception:
                            result = None

                        if result:
                            batch.append(result)
                            done += 1
                            if len(batch) >= _BATCH_SIZE:
                                store.save_thumbs_batch(batch)
                                batch.clear()
                        else:
                            failed += 1
                        progress.advance(task)
                        _submit_next()
        finally:
            # Worker threads each opened a per-thread SQLite connection that
            # would otherwise leak past the pool's lifetime; close them now.
            store.close_all()

    if batch:
        store.save_thumbs_batch(batch)

    console.print(
        f"[green]✓ 完成: {done} 成功[/green]"
        + (f", [yellow]{failed} 失败[/yellow]" if failed else "")
    )
