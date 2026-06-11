"""Video thumbnail extraction via ffmpeg (pipe mode, no temp files)."""
from __future__ import annotations

import io
import subprocess


def extract_frame(video_bytes: bytes, *, width: int = 400) -> bytes | None:
    """
    Extract the first keyframe from *video_bytes* and return it as JPEG bytes.

    Uses ffmpeg with stdin/stdout pipes — no temp files are written.
    Returns ``None`` if ffmpeg is not available or extraction fails.
    """
    cmd = [
        "ffmpeg", "-y",
        "-i", "pipe:0",
        "-vframes", "1",
        "-vf", f"scale={width}:-2",   # resize to width, keep aspect ratio
        "-f", "image2",
        "-vcodec", "mjpeg",
        "pipe:1",
    ]
    try:
        result = subprocess.run(
            cmd,
            input=video_bytes,
            capture_output=True,
            timeout=30,
        )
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
