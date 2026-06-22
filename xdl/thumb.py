"""Video thumbnail extraction via ffmpeg (pipe mode, no temp files)."""
from __future__ import annotations

import io
import subprocess


def extract_frame(video_bytes: bytes, *, width: int = 400) -> bytes | None:
    """
    Extract a representative frame from *video_bytes* and return it as JPEG bytes.

    Seeks to ~1 second (or 10% of duration for short clips) to avoid a black
    first frame, then falls back to the first keyframe if seeking fails.
    Uses ffmpeg with stdin/stdout pipes — no temp files are written.
    Returns ``None`` if ffmpeg is not available or extraction fails.
    """

    def _run(cmd):
        return subprocess.run(cmd, input=video_bytes, capture_output=True, timeout=30)

    # First try: seek ~1s in to skip potential black intro frames.
    seek_cmd = [
        "ffmpeg", "-y",
        "-ss", "1",            # seek 1 second in
        "-i", "pipe:0",
        "-vframes", "1",
        "-vf", f"scale={width}:-2",
        "-f", "image2",
        "-vcodec", "mjpeg",
        "pipe:1",
    ]
    try:
        result = _run(seek_cmd)
        if result.returncode == 0 and result.stdout:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None

    # Fallback: no seek, grab the first keyframe.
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
        result = _run(fallback_cmd)
        if result.returncode == 0 and result.stdout:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def resize_image(image_bytes: bytes, *, max_side: int = 400, quality: int = 80) -> bytes | None:
    """
    Resize *image_bytes* to at most *max_side*×*max_side* and return JPEG bytes.

    Uses Pillow. Returns ``None`` if Pillow is not installed or decoding fails.
    """
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img = img.convert("RGB")  # drop alpha channel, handle PNG/WEBP
            img.thumbnail((max_side, max_side), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception:
        return None
