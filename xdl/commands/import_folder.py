"""'import-folder' 命令 — 将本地文件夹的媒体导入到 SQLite 画廊。"""
from __future__ import annotations

import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Optional

import click

from .._helpers import console


_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
_VIDEO_EXTS = {".mp4", ".webm"}

_THUMB_BATCH = 50


def _detect_media_type(path: Path) -> str | None:
    """Return 'photo' or 'video' based on file extension, or None for unsupported files."""
    ext = path.suffix.lower()
    if ext in _IMAGE_EXTS:
        return "photo"
    if ext in _VIDEO_EXTS:
        return "video"
    return None


@click.command("import-folder")
@click.argument("folder", type=click.Path(exists=True, file_okay=False, resolve_path=True))
@click.option("--db", "db_path", default=None, help="目标 SQLite DB（默认使用 config 中的 db_path）。")
@click.option("--user-id", default=None, help="导入到已有用户的 user_id。")
@click.option("--new-user", is_flag=True, default=False, help="创建新用户。")
@click.option("--display-name", default=None, help="新用户的显示名。")
@click.option("--screen-name", default=None, help="新用户的 @handle。")
@click.option("--no-recursive", is_flag=True, default=False, help="不递归子文件夹。")
@click.option("--no-skip-existing", is_flag=True, default=False, help="不跳过已导入的文件。")
@click.option("--no-thumbs", is_flag=True, default=False, help="不自动生成缩略图。")
@click.option("--workers", default=4, show_default=True, type=int, help="缩略图生成并行线程数。")
def cmd_import_folder(
    folder: str,
    db_path: Optional[str],
    user_id: Optional[str],
    new_user: bool,
    display_name: Optional[str],
    screen_name: Optional[str],
    no_recursive: bool,
    no_skip_existing: bool,
    no_thumbs: bool,
    workers: int,
) -> None:
    """将本地文件夹中的图片/视频导入到 SQLite 画廊数据库。

    FOLDER 是包含媒体文件的本地文件夹路径。

    可以选择导入到已有用户（--user-id）或创建新用户（--new-user）。
    导入时会自动生成缩略图（除非指定 --no-thumbs）。
    """
    from ..config import load_config
    from ..store import SQLiteStore
    from ..thumb import extract_frame, resize_image
    from rich.progress import (
        BarColumn,
        Progress,
        SpinnerColumn,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
    )

    src = Path(folder)

    # --- Resolve DB path ---
    cfg = load_config()
    if db_path:
        db_file = Path(db_path).expanduser().resolve()
    else:
        db_path_str = cfg.get("db_path", "")
        if db_path_str:
            db_file = Path(db_path_str)
        else:
            output_dir = cfg.get("output_dir", "")
            db_file = Path(output_dir or ".") / "x-gallery.db"

    store = SQLiteStore(db_file)
    console.print(f"[dim]Target DB: {db_file}[/dim]")

    # --- Resolve user ---
    if new_user:
        uid = f"local_{uuid.uuid4().hex[:8]}"
        disp = (display_name or screen_name or uid).strip()
        screen = (screen_name or "").lstrip("@").strip()
        store.upsert_user(uid, screen, disp)
        console.print(
            f"[green]✓ 新建用户:[/green] {disp}"
            + (f" [dim](@{screen})[/dim]" if screen else "")
        )
    elif user_id:
        uid = user_id.strip()
        existing = store.get_user(uid)
        if existing:
            disp = existing.get("display_name") or existing.get("screen_name") or uid
            console.print(f"[dim]导入到已有用户: {disp}[/dim]")
        else:
            console.print(
                f"[yellow]⚠ 用户 '{uid}' 不存在，将自动创建。[/yellow]"
            )
            store.upsert_user(uid, "", uid)
    else:
        console.print("[red]错误:[/red] 必须指定 --user-id 或 --new-user")
        store.close_all()
        raise SystemExit(1)

    # --- Scan folder for media files ---
    files: list[tuple[Path, str, str]] = []
    glob_method = src.rglob if not no_recursive else src.glob
    for p in sorted(glob_method("*")):
        if not p.is_file():
            continue
        media_type = _detect_media_type(p)
        if media_type:
            files.append((p, p.name, media_type))

    if not files:
        console.print("[yellow]文件夹中未找到媒体文件。[/yellow]")
        store.close_all()
        return

    n_img = sum(1 for _, _, t in files if t == "photo")
    n_vid = len(files) - n_img
    parts = [f"{len(files)} 个文件"]
    if n_img:
        parts.append(f"{n_img} 图片")
    if n_vid:
        parts.append(f"{n_vid} 视频")
    console.print(f"[cyan]发现 {' · '.join(parts)}，开始导入…[/cyan]")

    imported = 0
    skipped = 0
    failed = 0
    thumb_ok = 0
    thumb_fail = 0

    def _gen_thumb(data: bytes, media_type: str) -> bytes | None:
        """Generate thumbnail bytes from raw media data."""
        if media_type == "video":
            return extract_frame(data)
        return resize_image(data)

    def _drain_thumb_batch(thumb_batch: list[tuple[str, str, bytes]]) -> None:
        if thumb_batch:
            store.save_thumbs_batch(thumb_batch)
            thumb_batch.clear()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("导入媒体", total=len(files))

        thumb_batch: list[tuple[str, str, bytes]] = []
        pending: dict = {}  # Future -> filename
        pool = ThreadPoolExecutor(max_workers=max(1, workers)) if not no_thumbs else None
        max_in_flight = max(1, workers) * 2

        def _process_thumb_result(fut: object, fname: str) -> None:
            nonlocal thumb_ok, thumb_fail
            try:
                jpeg = fut.result()
                if jpeg:
                    thumb_batch.append((uid, fname, jpeg))
                    thumb_ok += 1
                else:
                    thumb_fail += 1
            except Exception:
                thumb_fail += 1

        try:
            for file_path, filename, media_type in files:
                tweet_id = f"{uid}_import_{filename}"

                if not no_skip_existing and store.is_done(tweet_id, filename):
                    skipped += 1
                    progress.advance(task)
                    continue

                try:
                    data = file_path.read_bytes()
                    store.save_raw(
                        user_id=uid,
                        tweet_id=tweet_id,
                        filename=filename,
                        media_type=media_type,
                        url="",
                        data=data,
                    )
                    imported += 1

                    if pool:
                        # Bound memory: wait if too many thumbnails are in flight.
                        while len(pending) >= max_in_flight:
                            done_futs, _ = wait(list(pending.keys()), return_when=FIRST_COMPLETED)
                            for done in done_futs:
                                fname = pending.pop(done)
                                _process_thumb_result(done, fname)
                            _drain_thumb_batch(thumb_batch)

                        fut = pool.submit(_gen_thumb, data, media_type)
                        pending[fut] = filename

                except Exception as e:
                    failed += 1
                    console.print(f"[red]✗ {filename}: {e}[/red]")

                progress.advance(task)

            # Drain remaining thumbnail futures
            if pending:
                progress.update(task, description="[cyan]生成缩略图…[/cyan]")
                for fut in list(pending):
                    fname = pending.pop(fut)
                    _process_thumb_result(fut, fname)
                    if len(thumb_batch) >= _THUMB_BATCH:
                        _drain_thumb_batch(thumb_batch)
                _drain_thumb_batch(thumb_batch)

            if not no_thumbs:
                console.print(
                    f"[green]✓ 缩略图: {thumb_ok} 成功[/green]"
                    + (f", [yellow]{thumb_fail} 失败[/yellow]" if thumb_fail else "")
                )
        finally:
            if pool:
                pool.shutdown(wait=True)

    store.close_all()

    # Summary
    parts = [f"[green]{imported} 导入[/green]"]
    if skipped:
        parts.append(f"[dim]{skipped} 跳过[/dim]")
    if failed:
        parts.append(f"[red]{failed} 失败[/red]")
    console.print("  ".join(parts))
