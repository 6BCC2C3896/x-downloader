"""Generate a single-file HTML gallery from the download output directory."""

from __future__ import annotations

import re
from importlib import resources

from rich.console import Console

console = Console(legacy_windows=False)


def _read_static(name: str) -> str:
    """Read a bundled frontend asset from ``xdl/static/``."""
    return (resources.files("xdl") / "static" / name).read_text(encoding="utf-8")


def _snowflake_ms(tweet_id: str) -> int:
    """Decode a Twitter/X snowflake ID to a millisecond epoch timestamp."""
    try:
        return (int(tweet_id) >> 22) + 1288834974657
    except (ValueError, TypeError):
        return 0


def build_gallery_html(*, media_base: str = "/media", thumb_base: str = "/thumb") -> str:
    """Build and return the complete gallery HTML string (API-only mode)."""
    config_js = '\n'.join((
        "let USERS = [];",
        "const _API_MODE = true;",
        f'const _MEDIA_BASE = "{media_base}";',
        f'const _THUMB_BASE = "{thumb_base}";',
    ))
    _repl = {
        "__GALLERY_CSS__": _read_static("gallery.css"),
        "__CONFIG_JS__": config_js,
        "__GALLERY_JS__": _read_static("gallery.js"),
        "__META_TEXT__": "加载中…",
    }
    template = _read_static("gallery.html")
    return re.sub(
        "|".join(re.escape(k) for k in _repl),
        lambda m: _repl[m.group(0)],
        template,
    )


def json_str(s: str) -> str:
    """Minimal JSON-string encoding for embedding in JS."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def generate_gallery(output_dir: Path) -> None:
    """空操作 — 文件夹模式已移除。使用 xdl serve <db> 代替。"""
    pass

