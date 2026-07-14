"""Pack a SQLite gallery DB into a single .xgal binary file.

The .xgal format is a simple container designed for random-access reading
on platforms where SQLite is unavailable or restricted (e.g. HarmonyOS).

File layout (all integers little-endian):

    ┌───────────────────────────────────┐
    │ HEADER  (256 bytes, fixed)        │
    ├───────────────────────────────────┤
    │ STRING TABLE  (deduplicated UTF-8)│
    ├───────────────────────────────────┤
    │ USER INDEX    (64 bytes / entry)  │
    ├───────────────────────────────────┤
    │ MEDIA INDEX   (64 bytes / entry)  │
    ├───────────────────────────────────┤
    │ THUMBNAIL DATA (raw JPEG BLOBs)   │
    ├───────────────────────────────────┤
    │ MEDIA DATA    (raw image/video)   │
    ├───────────────────────────────────┤
    │ SETTINGS      (UTF-8 JSON)        │
    └───────────────────────────────────┘

Two-pass streaming writer: the first pass collects metadata and sizes
(without loading BLOB data) to pre-calculate offsets, then writes the
index sections.  The second pass streams BLOB data row-by-row directly
to the output file, so peak memory stays low even for multi-GB DBs.
"""
from __future__ import annotations

import json
import sqlite3
import struct
from collections.abc import Callable
from pathlib import Path

from ..gallery import _snowflake_ms

MAGIC = b"XGAL"
VERSION = 1
HEADER_SIZE = 256

_TYPE_CODES = {"photo": 0, "video": 1, "animated_gif": 2}


class _StringTable:
    """Deduplicating UTF-8 string table.  Returns (offset, length) pairs."""

    def __init__(self) -> None:
        self._data = bytearray()
        self._map: dict[str, tuple[int, int]] = {}

    def add(self, s: str) -> tuple[int, int]:
        if not s:
            return (0, 0)
        if s in self._map:
            return self._map[s]
        b = s.encode("utf-8")
        off = len(self._data)
        self._data.extend(b)
        self._map[s] = (off, len(b))
        return (off, len(b))

    @property
    def data(self) -> bytes:
        return bytes(self._data)


def write_xgal(
    db_path: str | Path,
    output_path: str | Path,
    *,
    progress_cb: Callable[[str, int, int], None] | None = None,
) -> int:
    """Read *db_path* SQLite DB and write a .xgal file to *output_path*.

    *progress_cb(description, completed, total)* is invoked periodically
    during the BLOB-streaming phase so callers can update a progress bar.
    *total* is ``0`` while metadata is still being collected.

    Returns the number of media items written.
    """
    db_path = Path(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    strs = _StringTable()

    # ── Pass 1: collect metadata + sizes (no BLOB data loaded) ──

    users = conn.execute(
        """
        SELECT s.user_id, u.screen_name, u.display_name, u.avatar_url, u.bio,
               u.followers_count, u.following_count, s.media_count, s.latest_at
        FROM user_stats s
        JOIN users u ON u.user_id = s.user_id
        WHERE s.media_count > 0
        ORDER BY u.display_name, u.screen_name
        """
    ).fetchall()

    uid_to_idx: dict[str, int] = {}
    for i, u in enumerate(users):
        uid_to_idx[u["user_id"]] = i
        # Prime the string table
        strs.add(u["user_id"])
        strs.add(u["screen_name"] or "")
        strs.add(u["display_name"] or "")
        strs.add(u["avatar_url"] or "")
        strs.add(u["bio"] or "")

    # Media metadata + sizes only (no data BLOB)
    # MUST use the same ordering as users (display_name, screen_name) so
    # that media_start offsets in user index entries are correct.
    media_meta = conn.execute(
        """
        SELECT m.user_id, m.filename, m.media_type, m.tweet_id,
               t.text AS tweet_text,
               LENGTH(m.data) AS data_size,
               LENGTH(th.data) AS thumb_size
        FROM media m
        JOIN users u ON u.user_id = m.user_id
        LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
        LEFT JOIN thumbnails th
               ON th.user_id = m.user_id AND th.filename = m.filename
        ORDER BY u.display_name, u.screen_name, m.id DESC
        """
    ).fetchall()

    # Prime string table for media strings
    for m in media_meta:
        strs.add(m["filename"])
        strs.add(m["tweet_id"] or "")
        strs.add(m["tweet_text"] or "")

    # ── Build index entries with pre-calculated offsets ──

    user_entries: list[bytes] = []
    media_start = 0
    for i, u in enumerate(users):
        latest_ts = _snowflake_ms(u["latest_at"]) if u["latest_at"] else 0
        entry = struct.pack(
            "<12I",
            *strs.add(u["user_id"]),
            *strs.add(u["screen_name"] or ""),
            *strs.add(u["display_name"] or ""),
            *strs.add(u["avatar_url"] or ""),
            *strs.add(u["bio"] or ""),
            u["followers_count"] or 0,
            u["following_count"] or 0,
        ) + struct.pack(
            "<IIQ",
            u["media_count"],
            media_start,
            latest_ts,
        )
        user_entries.append(entry)
        media_start += u["media_count"]

    # Calculate data offsets (cumulative)
    media_entries: list[bytes] = []
    thumb_cur = 0
    media_cur = 0
    for m in media_meta:
        uid = m["user_id"]
        uidx = uid_to_idx.get(uid, 0)
        ts = _snowflake_ms(m["tweet_id"]) if m["tweet_id"] else 0
        mtype = _TYPE_CODES.get(m["media_type"], 0)

        m_size = m["data_size"] or 0
        t_size = m["thumb_size"] or 0

        m_off = media_cur
        t_off = thumb_cur if t_size > 0 else 0

        entry = struct.pack(
            "<I 6I B3x Q QI QI",
            uidx,
            *strs.add(m["filename"]),
            *strs.add(m["tweet_id"] or ""),
            *strs.add(m["tweet_text"] or ""),
            mtype,
            ts,
            m_off,
            m_size,
            t_off,
            t_size,
        )
        media_entries.append(entry)
        media_cur += m_size
        thumb_cur += t_size

    # ── Settings ──
    fav_row = conn.execute(
        "SELECT value FROM settings WHERE key='gallery_favorites_v1'"
    ).fetchone()
    theme_row = conn.execute(
        "SELECT value FROM settings WHERE key='gallery_theme'"
    ).fetchone()
    settings = json.dumps(
        {
            "favorites": json.loads(fav_row["value"]) if fav_row and fav_row["value"] else {},
            "theme": theme_row["value"] if theme_row and theme_row["value"] else "dark",
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    # ── Calculate section offsets ──
    str_data = strs.data
    user_idx = b"".join(user_entries)
    media_idx = b"".join(media_entries)

    str_off = HEADER_SIZE
    user_off = str_off + len(str_data)
    media_idx_off = user_off + len(user_idx)
    thumb_off = media_idx_off + len(media_idx)
    media_off = thumb_off + thumb_cur  # thumb_cur = total thumb data size
    settings_off = media_off + media_cur  # media_cur = total media data size
    total_bytes = thumb_cur + media_cur

    # ── Write header + indexes ──
    with open(output_path, "wb") as f:
        written = 0
        if progress_cb and total_bytes:
            progress_cb("准备写入…", 0, total_bytes)
        header = bytearray(HEADER_SIZE)
        struct.pack_into(
            "<4sHHII", header, 0,
            MAGIC, VERSION, 0,
            len(users), len(media_meta),
        )
        struct.pack_into("<QQ", header, 20, str_off, len(str_data))
        struct.pack_into("<QQ", header, 36, user_off, len(user_idx))
        struct.pack_into("<QQ", header, 52, media_idx_off, len(media_idx))
        struct.pack_into("<QQ", header, 68, thumb_off, thumb_cur)
        struct.pack_into("<QQ", header, 84, media_off, media_cur)
        struct.pack_into("<QQ", header, 100, settings_off, len(settings))

        f.write(header)
        f.write(str_data)
        f.write(user_idx)
        f.write(media_idx)

        # ── Pass 2: stream BLOB data row-by-row ──

        # Thumbnails (query with actual BLOB data)
        # Same ordering as media_meta above.
        thumb_cursor = conn.execute(
            """
            SELECT m.user_id, m.filename, th.data AS thumb_data
            FROM media m
            JOIN users u ON u.user_id = m.user_id
            INNER JOIN thumbnails th
                   ON th.user_id = m.user_id AND th.filename = m.filename
            ORDER BY u.display_name, u.screen_name, m.id DESC
            """
        )
        for row in thumb_cursor:
            data = row["thumb_data"]
            if data:
                b = bytes(data)
                f.write(b)
                written += len(b)
                if progress_cb:
                    progress_cb("写入缩略图…", written, total_bytes)

        # Media BLOBs (stream row-by-row, don't fetchall)
        # Same ordering as media_meta above.
        media_cursor = conn.execute(
            """
            SELECT m.user_id, m.filename, m.data
            FROM media m
            JOIN users u ON u.user_id = m.user_id
            ORDER BY u.display_name, u.screen_name, m.id DESC
            """
        )
        for row in media_cursor:
            data = row["data"]
            if data:
                b = bytes(data)
                f.write(b)
                written += len(b)
            if progress_cb:
                progress_cb("写入媒体数据…", written, total_bytes)

        # Settings
        f.write(settings)

    conn.close()
    return len(media_meta)
