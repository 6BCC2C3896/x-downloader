"""Gallery helpers — snowflake timestamp decoding + legacy stubs.

The old vanilla-JS gallery (gallery.html / gallery.css / gallery.js) has been
replaced by the Vue 3 SPA build in ``xdl/static/dist/``.  This module now
retains only the helpers that other modules still import:

* :func:`_snowflake_ms` — decode a Twitter/X snowflake ID to epoch millis.
* :func:`generate_gallery` — no-op stub kept so legacy callers don't break.
"""

from __future__ import annotations

from pathlib import Path

from rich.console import Console

console = Console(legacy_windows=False)


def _snowflake_ms(tweet_id: str) -> int:
    """Decode a Twitter/X snowflake ID to a millisecond epoch timestamp."""
    try:
        return (int(tweet_id) >> 22) + 1288834974657
    except (ValueError, TypeError):
        return 0


def generate_gallery(output_dir: Path) -> None:
    """No-op — folder mode has been removed.  Use ``xdl serve <db>`` instead."""
    pass
