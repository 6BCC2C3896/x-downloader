"""'thumbs' 命令 - 在 SQLite 相册数据库中预生成视频/GIF/图片缩略图。"""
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
@click.option("--force", is_flag=True, default=False, help="重新生成已存在的缩略图。")
@click.option("--workers", default=4, show_default=True, help="并行工作线程数。")
@click.option("--no-images", is_flag=True, default=False, help="跳过图片缩略图（仅生成视频/GIF）。")
def cmd_thumbs(db: Optional[str], force: bool, workers: int, no_images: bool) -> None:
    """在 SQLite 相册数据库中预生成视频/GIF/图片缩略图。

    DB 默认使用 config 中的 db_path（或 output_dir/x-gallery.db）。
    缩略图存回同一个 .db 文件，并通过
    ``xdl serve`` 的 ``/thumb/{user_id}/{filename}`` 提供访问。
    """
    from rich.progress import (
        BarColumn,
        Progress,
        SpinnerColumn,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
    )

    from ..store import SQLiteStore
    from ..thumb import extract_frame, ffmpeg_available, pillow_available, resize_image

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
            "[red]✗ 未找到数据库。[/red] "
            "传入 [bold].db[/bold] 文件或设置 [bold]config --db[/bold]。"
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

    # Pre-flight dependency checks
    has_ffmpeg = ffmpeg_available()
    has_pillow = pillow_available()
    if n_video and not has_ffmpeg:
        console.print("[yellow]⚠ 未找到 ffmpeg，视频/GIF 缩略图将跳过。[/yellow]")
        console.print("[dim]  安装 ffmpeg: https://ffmpeg.org/download.html[/dim]")
    if n_image and not has_pillow:
        console.print("[yellow]⚠ 未安装 Pillow，图片缩略图将跳过。[/yellow]")
        console.print("[dim]  安装 Pillow: pip install Pillow[/dim]")

    done = failed = 0
    errors: list[str] = []
    batch: list[tuple[str, str, bytes]] = []

    def _process(job: tuple[str, str, str]) -> tuple[str, str, bytes | None, str | None]:
        """Return (user_id, filename, jpeg_or_None, error_msg_or_None)."""
        user_id, filename, media_type = job
        data = store.get_media_blob(user_id, filename)
        if not data:
            return (user_id, filename, None, "media BLOB 为空")
        if media_type in ("video", "animated_gif"):
            if not has_ffmpeg:
                return (user_id, filename, None, "ffmpeg 未安装")
            jpeg = extract_frame(data)
            if not jpeg:
                return (user_id, filename, None, "ffmpeg 提取帧失败")
        else:
            if not has_pillow:
                return (user_id, filename, None, "Pillow 未安装")
            jpeg = resize_image(data)
            if not jpeg:
                return (user_id, filename, None, "图片解码/缩放失败")
        return (user_id, filename, jpeg, None)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("生成缩略图", total=len(jobs))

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
                            user_id, fname, jpeg, err = future.result()
                        except Exception as exc:
                            jpeg = None
                            err = f"异常: {exc!r}"

                        if jpeg:
                            batch.append((user_id, fname, jpeg))
                            done += 1
                            if len(batch) >= _BATCH_SIZE:
                                store.save_thumbs_batch(batch)
                                batch.clear()
                        else:
                            failed += 1
                            if len(errors) < 10:
                                errors.append(f"  {filename}: {err}")
                        progress.advance(task)
                        _submit_next()
        finally:
            store.close_all()

    if batch:
        store.save_thumbs_batch(batch)

    console.print(
        f"[green]✓ 完成: {done} 成功[/green]"
        + (f", [yellow]{failed} 失败[/yellow]" if failed else "")
    )
    if errors:
        console.print("[dim]失败详情:[/dim]")
        for e in errors:
            console.print(f"[red]{e}[/red]")
        if failed > len(errors):
            console.print(f"[dim]  ...及另外 {failed - len(errors)} 个[/dim]")
