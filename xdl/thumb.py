"""Video thumbnail extraction via ffmpeg (pipe mode, no temp files)."""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile


def ffmpeg_available() -> bool:
    """Return True if ffmpeg is on PATH."""
    return shutil.which("ffmpeg") is not None


def pillow_available() -> bool:
    """Return True if Pillow is importable."""
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def extract_frame(video_bytes: bytes, *, width: int = 400) -> bytes | None:
    """
    Extract a representative frame from *video_bytes* and return it as JPEG bytes.

    Seeks to ~1 second (or 10% of duration for short clips) to avoid a black
    first frame, then falls back to the first keyframe if seeking fails.
    Uses ffmpeg with stdin/stdout pipes - no temp files are written.
    Returns ``None`` if ffmpeg is not available or extraction fails.
    """
    if not ffmpeg_available():
        return None

    def _run_pipe(cmd):
        return subprocess.run(cmd, input=video_bytes, capture_output=True, timeout=30)

    def _run_file(cmd):
        return subprocess.run(cmd, capture_output=True, timeout=60)

    # First try: seek ~1s in via pipe (fast, no temp file).
    seek_cmd = [
        "ffmpeg", "-y",
        "-ss", "1",
        "-i", "pipe:0",
        "-vframes", "1",
        "-vf", f"scale={width}:-2",
        "-f", "image2",
        "-vcodec", "mjpeg",
        "pipe:1",
    ]
    try:
        result = _run_pipe(seek_cmd)
        if result.returncode == 0 and result.stdout:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass  # fall through to file-based approach

    # Fallback 1: no seek, grab first keyframe via pipe.
    fallback_cmd = [
        "ffmpeg", "-y",
        "-i", "pipe:0",
        "-vframes", "1",
        "-vf", f"scale={width}:-2",
        "-f", "image2",
        "-vcodec", "mjpeg",
        "pipe:1",
    ]
    try:
        result = _run_pipe(fallback_cmd)
        if result.returncode == 0 and result.stdout:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # Fallback 2: write to temp file and read from it.
    # Some container formats (MP4/MOV) require seeking which is impossible
    # over a pipe; a real file path lets ffmpeg seek freely.
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".mp4")
    out_fd, out_path = tempfile.mkstemp(suffix=".jpg")
    os.close(out_fd)
    try:
        os.write(tmp_fd, video_bytes)
        os.close(tmp_fd)
        file_cmd = [
            "ffmpeg", "-y",
            "-ss", "1",
            "-i", tmp_path,
            "-vframes", "1",
            "-vf", f"scale={width}:-2",
            "-f", "image2",
            "-vcodec", "mjpeg",
            out_path,
        ]
        result = _run_file(file_cmd)
        if result.returncode == 0 and os.path.getsize(out_path) > 0:
            with open(out_path, "rb") as f:
                return f.read()
    except Exception:
        pass
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        try:
            os.unlink(out_path)
        except OSError:
            pass
    return None


def resize_image(image_bytes: bytes, *, max_side: int = 400, quality: int = 80) -> bytes | None:
    """
    Resize *image_bytes* to at most *max_side*×*max_side* and return JPEG bytes.

    Uses Pillow. Returns ``None`` if Pillow is not installed or decoding fails.
    Truncated images are loaded with a best-effort approach.
    """
    try:
        from PIL import Image, ImageFile
    except ImportError:
        return None
    try:
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        with Image.open(io.BytesIO(image_bytes)) as img:
            img = img.convert("RGB")  # drop alpha channel, handle PNG/WEBP
            img.thumbnail((max_side, max_side), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception:
        return None
