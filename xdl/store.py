"""SQLite media store — single-file alternative to folder-based storage.

All images and videos are stored as BLOBs inside a single .db file,
so no folder tree is visible on disk.

Schema
------
users  — one row per unique author
media  — one row per downloaded file (tweet_id + filename must be unique)
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from .media_parser import MediaItem


class SQLiteStore:
    """Read/write media to a self-contained SQLite database."""

    # Schema version history:
    #   1 — base tables (users, media, thumbnails, settings, user_stats,
    #       image_embeddings) + triggers
    #   2 — add sha256 + dhash columns to media (deduplication)
    #   4 — add tweets table (tweet text stored once per tweet) and extend users
    #       with profile fields (avatar_url, bio, followers_count, following_count)
    _SCHEMA_VERSION = 4

    # Dimension used by the default CLIP model
    # (OFA-Sys/chinese-clip-vit-base-patch16). The sqlite-vec vec0 index is
    # created with this dimension; embeddings of other dimensions fall back to
    # the pure-numpy search path.
    _VEC_DIM_FALLBACK = 512

    def __init__(self, db_path: Path) -> None:
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._all_conns: list[sqlite3.Connection] = []
        self._conns_lock = threading.Lock()
        self._vec_available = self._check_vec_available()
        self._setup()

    @staticmethod
    def _check_vec_available() -> bool:
        """Return True if the sqlite-vec extension can be imported."""
        try:
            import sqlite_vec  # noqa: F401
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_conn(self) -> sqlite3.Connection:
        """Return (or lazily create) the per-thread persistent connection."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA cache_size=-65536")    # 64 MB page cache
            conn.execute("PRAGMA mmap_size=268435456")  # 256 MB memory-mapped I/O
            conn.execute("PRAGMA temp_store=MEMORY")
            if self._vec_available:
                try:
                    import sqlite_vec
                    conn.enable_load_extension(True)
                    sqlite_vec.load(conn)
                    conn.enable_load_extension(False)
                except Exception:
                    self._vec_available = False
            self._local.conn = conn
            with self._conns_lock:
                self._all_conns.append(conn)
        return conn

    def close_all(self) -> None:
        """Close every per-thread connection opened so far.

        Connections are created lazily per thread (see :meth:`_get_conn`) and
        cached in ``threading.local``. When work happens in a thread pool, the
        worker threads — and their connections — would otherwise outlive the
        task and leak (leaving ``-wal``/``-shm`` files un-checkpointed). Call
        this once all threads are done. ``check_same_thread=False`` makes it
        safe to close from the main thread. The store stays usable afterwards:
        a fresh connection is opened on the next access.
        """
        with self._conns_lock:
            conns = self._all_conns
            self._all_conns = []
        for conn in conns:
            try:
                conn.close()
            except Exception:
                pass
        self._local = threading.local()

    @contextmanager
    def _conn(self) -> Generator[sqlite3.Connection, None, None]:
        conn = self._get_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise

    def _setup(self) -> None:
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id             INTEGER PRIMARY KEY,
                    user_id        TEXT UNIQUE NOT NULL,
                    screen_name    TEXT,
                    display_name   TEXT,
                    avatar_url     TEXT,
                    bio            TEXT,
                    followers_count INTEGER,
                    following_count INTEGER,
                    profile_cached_at TEXT
                );

                CREATE TABLE IF NOT EXISTS tweets (
                    tweet_id    TEXT PRIMARY KEY,
                    user_id     TEXT NOT NULL,
                    text        TEXT,
                    created_at  TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_tweets_user ON tweets(user_id);

                CREATE TABLE IF NOT EXISTS media (
                    id            INTEGER PRIMARY KEY,
                    user_id       TEXT NOT NULL,
                    tweet_id      TEXT NOT NULL,
                    filename      TEXT NOT NULL,
                    media_type    TEXT NOT NULL,
                    url           TEXT,
                    data          BLOB NOT NULL,
                    downloaded_at TEXT DEFAULT (datetime('now')),
                    sha256        TEXT,
                    dhash         INTEGER,
                    UNIQUE(tweet_id, filename)
                );

                CREATE INDEX IF NOT EXISTS idx_media_user ON media(user_id);
                CREATE INDEX IF NOT EXISTS idx_media_tweet ON media(tweet_id);
                CREATE INDEX IF NOT EXISTS idx_media_user_id ON media(user_id, id);

                CREATE TABLE IF NOT EXISTS thumbnails (
                    user_id  TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    data     BLOB NOT NULL,
                    PRIMARY KEY (user_id, filename)
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                );

                -- Per-user aggregate cache to avoid GROUP BY scans on every
                -- gallery page load. Maintained incrementally via triggers.
                CREATE TABLE IF NOT EXISTS user_stats (
                    user_id     TEXT PRIMARY KEY,
                    media_count INTEGER NOT NULL DEFAULT 0,
                    latest_at   TEXT,
                    latest_id   INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_user_stats_count
                    ON user_stats(media_count);
                CREATE INDEX IF NOT EXISTS idx_user_stats_latest
                    ON user_stats(latest_at);

                CREATE TABLE IF NOT EXISTS image_embeddings (
                    user_id   TEXT NOT NULL,
                    filename  TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    dim       INTEGER,
                    PRIMARY KEY (user_id, filename)
                );
                CREATE INDEX IF NOT EXISTS idx_emb_user ON image_embeddings(user_id);

                -- Auto-maintain user_stats on every media insert/delete so
                -- read queries can stay O(1).
                CREATE TRIGGER IF NOT EXISTS trg_user_stats_ins
                AFTER INSERT ON media
                BEGIN
                    INSERT INTO user_stats (user_id, media_count, latest_at, latest_id)
                    VALUES (NEW.user_id, 1, NEW.downloaded_at, NEW.id)
                    ON CONFLICT(user_id) DO UPDATE SET
                        media_count = media_count + 1,
                        latest_at   = CASE WHEN NEW.downloaded_at > latest_at
                                           THEN NEW.downloaded_at ELSE latest_at END,
                        latest_id   = CASE WHEN NEW.id > latest_id
                                           THEN NEW.id ELSE latest_id END;
                END;

                CREATE TRIGGER IF NOT EXISTS trg_user_stats_del
                AFTER DELETE ON media
                BEGIN
                    UPDATE user_stats
                    SET media_count = media_count - 1
                    WHERE user_id = OLD.user_id;
                    DELETE FROM user_stats WHERE user_id = OLD.user_id AND media_count <= 0;
                END;
            """)

            # ------------------------------------------------------------------
            # Schema migrations
            # ------------------------------------------------------------------
            row = conn.execute(
                "SELECT value FROM settings WHERE key='schema_version'"
            ).fetchone()
            version = int(row["value"]) if row and row["value"] else 0

            if version < 1:
                # Base tables already created via CREATE TABLE IF NOT EXISTS above.
                version = 1

            if version < 2:
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(media)").fetchall()}
                if "sha256" not in cols:
                    conn.execute("ALTER TABLE media ADD COLUMN sha256 TEXT")
                if "dhash" not in cols:
                    conn.execute("ALTER TABLE media ADD COLUMN dhash INTEGER")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_media_sha256 ON media(sha256)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_media_dhash ON media(dhash)")
                version = 2

            if version < 3:
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(image_embeddings)").fetchall()}
                if "dim" not in cols:
                    conn.execute("ALTER TABLE image_embeddings ADD COLUMN dim INTEGER")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_emb_dim ON image_embeddings(dim)")
                # Backfill dim for embeddings created before this column existed.
                conn.execute("""
                    UPDATE image_embeddings
                    SET dim = CAST(LENGTH(embedding) / 4 AS INTEGER)
                    WHERE dim IS NULL
                """)
                version = 3

            if version < 4:
                # Add tweets table to store tweet text once per tweet.
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS tweets (
                        tweet_id   TEXT PRIMARY KEY,
                        user_id    TEXT NOT NULL,
                        text       TEXT,
                        created_at TEXT
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_tweets_user ON tweets(user_id)")

                # Extend users table with cached profile fields.
                user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
                if "avatar_url" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN avatar_url TEXT")
                if "bio" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN bio TEXT")
                if "followers_count" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN followers_count INTEGER")
                if "following_count" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN following_count INTEGER")
                if "profile_cached_at" not in user_cols:
                    conn.execute("ALTER TABLE users ADD COLUMN profile_cached_at TEXT")
                version = 4

            # Persist current schema version.
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('schema_version', ?)",
                (str(self._SCHEMA_VERSION),),
            )

            # One-time backfill: if user_stats is empty but media exists, rebuild.
            row = conn.execute("SELECT COUNT(*) AS n FROM user_stats").fetchone()
            if (row["n"] if row else 0) == 0:
                m_row = conn.execute("SELECT COUNT(*) AS n FROM media LIMIT 1").fetchone()
                if (m_row["n"] if m_row else 0) > 0:
                    cols = {r["name"] for r in conn.execute("PRAGMA table_info(media)").fetchall()}
                    if "downloaded_at" in cols:
                        conn.executescript("""
                            INSERT INTO user_stats (user_id, media_count, latest_at, latest_id)
                            SELECT user_id, COUNT(*), MAX(downloaded_at), MAX(id)
                            FROM media
                            GROUP BY user_id;
                        """)
                    else:
                        conn.executescript("""
                            INSERT INTO user_stats (user_id, media_count, latest_at, latest_id)
                            SELECT user_id, COUNT(*), datetime('now'), MAX(id)
                            FROM media
                            GROUP BY user_id;
                        """)

            # ------------------------------------------------------------------
            # Optional sqlite-vec index for fast vector similarity search.
            # This is separate from schema versioning because it is an optional
            # extension; if sqlite-vec is not installed, the numpy fallback
            # path continues to work.
            # ------------------------------------------------------------------
            if self._vec_available:
                self._setup_vec_index(conn)

    def _vec_dim(self, conn: sqlite3.Connection) -> int | None:
        """Return the dimension of the sqlite-vec vec0 index, or None."""
        row = conn.execute("SELECT value FROM settings WHERE key='vec_dim'").fetchone()
        if row and row["value"]:
            return int(row["value"])
        row = conn.execute("SELECT dim FROM image_embeddings WHERE dim IS NOT NULL LIMIT 1").fetchone()
        if row and row["dim"]:
            return int(row["dim"])
        return None

    def _vec_table_exists(self, conn: sqlite3.Connection) -> bool:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='vec_embeddings'"
        ).fetchone() is not None

    def _backfill_vec_index(self, conn: sqlite3.Connection, vec_dim: int) -> None:
        """Copy existing image_embeddings of the matching dimension into vec0."""
        byte_len = vec_dim * 4
        rows = conn.execute(
            """
            SELECT m.id, e.embedding
            FROM image_embeddings e
            JOIN media m ON m.user_id = e.user_id AND m.filename = e.filename
            WHERE (e.dim = ? OR e.dim IS NULL) AND LENGTH(e.embedding) = ?
            """,
            (vec_dim, byte_len),
        ).fetchall()
        for row in rows:
            conn.execute(
                "INSERT INTO vec_embeddings(rowid, embedding) VALUES (?, ?)",
                (row["id"], row["embedding"]),
            )

    def _ensure_vec_table(self, conn: sqlite3.Connection, vec_dim: int) -> bool:
        """Create the vec0 table with *vec_dim* if it does not exist."""
        if not self._vec_available:
            return False
        if self._vec_table_exists(conn):
            return True
        try:
            conn.execute(
                f"CREATE VIRTUAL TABLE vec_embeddings USING vec0(embedding float[{vec_dim}] distance_metric=cosine)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('vec_dim', ?)",
                (str(vec_dim),),
            )
            self._backfill_vec_index(conn, vec_dim)
            return True
        except Exception:
            self._vec_available = False
            return False

    def _setup_vec_index(self, conn: sqlite3.Connection) -> None:
        """Set up the sqlite-vec index when opening a store."""
        vec_dim = self._vec_dim(conn)
        if vec_dim is None:
            # No embeddings yet; table will be created lazily on first save.
            return
        self._ensure_vec_table(conn, vec_dim)

    def rebuild_user_stats(self) -> int:
        """Drop and recompute user_stats from scratch. Returns rows written."""
        with self._conn() as conn:
            conn.execute("DELETE FROM user_stats")
            cur = conn.execute("""
                INSERT INTO user_stats (user_id, media_count, latest_at, latest_id)
                SELECT user_id, COUNT(*), MAX(downloaded_at), MAX(id)
                FROM media
                GROUP BY user_id
            """)
            return cur.rowcount

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def is_done(self, tweet_id: str, filename: str) -> bool:
        """Return True if this file is already in the store."""
        with self._conn() as conn:
            return conn.execute(
                "SELECT 1 FROM media WHERE tweet_id=? AND filename=?",
                (tweet_id, filename),
            ).fetchone() is not None

    def upsert_user(
        self,
        user_id: str,
        screen_name: str,
        display_name: str,
        profile: dict | None = None,
    ) -> None:
        """Insert or update a user record, optionally caching profile fields."""
        if profile is None:
            # Only update basic fields; preserve any cached profile columns.
            with self._conn() as conn:
                conn.execute(
                    """
                    INSERT INTO users (user_id, screen_name, display_name)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        screen_name  = excluded.screen_name,
                        display_name = excluded.display_name
                    """,
                    (user_id, screen_name, display_name),
                )
            return

        avatar_url = profile.get("avatar_url", "")
        bio = profile.get("bio", "")
        followers_count = profile.get("followers_count", 0)
        following_count = profile.get("following_count", 0)
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO users
                    (user_id, screen_name, display_name, avatar_url, bio,
                     followers_count, following_count, profile_cached_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(user_id) DO UPDATE SET
                    screen_name        = excluded.screen_name,
                    display_name       = excluded.display_name,
                    avatar_url         = excluded.avatar_url,
                    bio                = excluded.bio,
                    followers_count    = excluded.followers_count,
                    following_count    = excluded.following_count,
                    profile_cached_at  = excluded.profile_cached_at
                """,
                (user_id, screen_name, display_name, avatar_url, bio,
                 followers_count, following_count),
            )

    def upsert_tweet(
        self,
        tweet_id: str,
        user_id: str,
        text: str = "",
        created_at: str = "",
        *,
        update_existing: bool = False,
    ) -> None:
        """Insert or update a tweet record.

        *update_existing* controls whether an existing row is overwritten.
        When False (default), existing rows are left untouched.
        """
        with self._conn() as conn:
            if update_existing:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO tweets (tweet_id, user_id, text, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (tweet_id, user_id, text or "", created_at or ""),
                )
            else:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tweets (tweet_id, user_id, text, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (tweet_id, user_id, text or "", created_at or ""),
                )

    def list_tweet_ids(self) -> list[dict]:
        """Return all distinct tweet IDs referenced by media rows.

        Returns dicts with keys: ``tweet_id``, ``user_id``, ``has_text``
        (True if a non-empty text exists in the tweets table).
        """
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT m.tweet_id, m.user_id,
                       CASE WHEN t.tweet_id IS NOT NULL AND COALESCE(t.text, '') != ''
                            THEN 1 ELSE 0 END AS has_text
                FROM media m
                LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
                ORDER BY m.tweet_id DESC
                """
            ).fetchall()
        return [
            {"tweet_id": r["tweet_id"], "user_id": r["user_id"], "has_text": bool(r["has_text"])}
            for r in rows
        ]

    def count_tweets_missing_text(self) -> int:
        """Count media rows whose tweet has no text stored yet."""
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS n
                FROM media m
                LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
                WHERE t.tweet_id IS NULL OR COALESCE(t.text, '') = ''
                """
            ).fetchone()
        return int(row["n"]) if row else 0

    def get_user(self, user_id: str) -> dict | None:
        """Return a user record by user_id, or None if not found."""
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT user_id, screen_name, display_name, avatar_url, bio,
                       followers_count, following_count, profile_cached_at
                FROM users WHERE user_id=?
                """,
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def save(self, item: MediaItem, data: bytes) -> None:
        """Store a downloaded media item as a BLOB (upserts author record and tweet in same transaction)."""
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, screen_name, display_name)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    screen_name  = excluded.screen_name,
                    display_name = excluded.display_name
                """,
                (item.author_id, item.author_screen_name, item.author_full_name),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO tweets (tweet_id, user_id, text, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (item.tweet_id, item.author_id, item.tweet_text or "", item.tweet_created_at or ""),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO media
                    (user_id, tweet_id, filename, media_type, url, data)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    item.author_id,
                    item.tweet_id,
                    item.filename,
                    item.media_type,
                    item.url,
                    data,
                ),
            )

    def save_raw(
        self,
        *,
        user_id: str,
        tweet_id: str,
        filename: str,
        media_type: str,
        url: str,
        data: bytes,
        tweet_text: str = "",
    ) -> None:
        """Low-level insert: store raw bytes without a MediaItem object."""
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO tweets (tweet_id, user_id, text, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (tweet_id, user_id, tweet_text or "", ""),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO media
                    (user_id, tweet_id, filename, media_type, url, data)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, tweet_id, filename, media_type, url, data),
            )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def list_users(self) -> list[dict]:
        """Return all users that have at least one media file, with file counts."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT s.user_id, u.screen_name, u.display_name, u.avatar_url, u.bio,
                       u.followers_count, u.following_count, u.profile_cached_at,
                       s.media_count, s.latest_at
                FROM user_stats s
                JOIN users u ON u.user_id = s.user_id
                WHERE s.media_count > 0
                ORDER BY u.display_name, u.screen_name
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def list_all_users(self) -> list[dict]:
        """Return every user in the users table, including those with no media."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT u.user_id, u.screen_name, u.display_name, u.avatar_url, u.bio,
                       u.followers_count, u.following_count, u.profile_cached_at,
                       COALESCE(s.media_count, 0) AS media_count, s.latest_at
                FROM users u
                LEFT JOIN user_stats s ON s.user_id = u.user_id
                ORDER BY u.display_name, u.screen_name
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def list_users_with_previews(self, preview_limit: int = 6) -> list[dict]:
        """Return users + count + first *preview_limit* items — 2 queries total (no N+1)."""
        with self._conn() as conn:
            users_rows = conn.execute(
                """
                SELECT s.user_id, u.screen_name, u.display_name, u.avatar_url, u.bio,
                       u.followers_count, u.following_count, u.profile_cached_at,
                       s.media_count, s.latest_at
                FROM user_stats s
                JOIN users u ON u.user_id = s.user_id
                WHERE s.media_count > 0
                ORDER BY u.display_name, u.screen_name
                """
            ).fetchall()

            if not users_rows:
                return []

            # Fetch the first preview_limit rows per user with a single window-function query.
            # ROW_NUMBER() OVER (...) is available in SQLite 3.25+ (Python 3.10 ships 3.37+).
            preview_rows = conn.execute(
                """
                SELECT user_id, filename, media_type, has_thumb FROM (
                    SELECT m.user_id, m.filename, m.media_type,
                           CASE WHEN t.user_id IS NOT NULL THEN 1 ELSE 0 END AS has_thumb,
                           ROW_NUMBER() OVER (PARTITION BY m.user_id ORDER BY m.id DESC) AS rn
                    FROM media m
                    LEFT JOIN thumbnails t
                           ON t.user_id = m.user_id AND t.filename = m.filename
                ) WHERE rn <= ?
                """,
                (preview_limit,),
            ).fetchall()

        preview_map: dict[str, list[dict]] = {}
        for row in preview_rows:
            uid = row["user_id"]
            preview_map.setdefault(uid, []).append(
                {
                    "filename": row["filename"],
                    "media_type": row["media_type"],
                    "has_thumb": bool(row["has_thumb"]),
                }
            )

        return [
            {**dict(u), "preview": preview_map.get(u["user_id"], [])}
            for u in users_rows
        ]

    def count_users(self, query: str = "") -> int:
        """Count users that have media (filtered by *query* substring on name/handle/uid)."""
        with self._conn() as conn:
            if query:
                pat = f"%{query.lower()}%"
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS n
                    FROM user_stats s
                    JOIN users u ON u.user_id = s.user_id
                    WHERE s.media_count > 0
                      AND (LOWER(COALESCE(u.display_name,'')) LIKE ?
                           OR LOWER(COALESCE(u.screen_name,'')) LIKE ?
                           OR LOWER(s.user_id) LIKE ?)
                    """,
                    (pat, pat, pat),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM user_stats WHERE media_count > 0"
                ).fetchone()
        return int(row["n"]) if row else 0

    def list_users_paginated(
        self,
        offset: int = 0,
        limit: int = 50,
        sort: str = "name",
        query: str = "",
        preview_limit: int = 6,
    ) -> list[dict]:
        """Paginated user list with previews — backed by user_stats cache.

        *sort* ∈ {'name', 'count', 'recent'}
        *query* — case-insensitive substring filter on display/screen/uid
        Returns dicts with keys: user_id, screen_name, display_name,
        media_count, latest_at, preview[].
        """
        if sort == "count":
            order_sql = "s.media_count DESC, u.display_name, u.screen_name"
        elif sort == "recent":
            order_sql = "s.latest_id DESC, u.display_name, u.screen_name"
        else:
            order_sql = "u.display_name, u.screen_name"

        params: list = []
        where = "WHERE s.media_count > 0"
        if query:
            pat = f"%{query.lower()}%"
            where += (
                " AND (LOWER(COALESCE(u.display_name,'')) LIKE ?"
                " OR LOWER(COALESCE(u.screen_name,'')) LIKE ?"
                " OR LOWER(s.user_id) LIKE ?)"
            )
            params.extend([pat, pat, pat])

        sql_users = f"""
            SELECT s.user_id, u.screen_name, u.display_name, u.avatar_url, u.bio,
                   u.followers_count, u.following_count, u.profile_cached_at,
                   s.media_count, s.latest_at
            FROM user_stats s
            JOIN users u ON u.user_id = s.user_id
            {where}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
        """
        params.extend([int(limit), int(offset)])

        with self._conn() as conn:
            users_rows = conn.execute(sql_users, params).fetchall()
            if not users_rows:
                return []

            uids = [r["user_id"] for r in users_rows]

            # Batch preview query — single SQL instead of N+1 per-user queries.
            placeholders = ",".join("?" for _ in uids)
            preview_rows = conn.execute(
                f"""
                SELECT user_id, filename, media_type, has_thumb FROM (
                    SELECT m.user_id, m.filename, m.media_type,
                           CASE WHEN t.user_id IS NOT NULL THEN 1 ELSE 0 END AS has_thumb,
                           ROW_NUMBER() OVER (PARTITION BY m.user_id ORDER BY m.id DESC) AS rn
                    FROM media m
                    LEFT JOIN thumbnails t
                           ON t.user_id = m.user_id AND t.filename = m.filename
                    WHERE m.user_id IN ({placeholders})
                ) WHERE rn <= ?
                """,
                (*uids, preview_limit),
            ).fetchall()

        preview_map: dict[str, list[dict]] = {}
        for row in preview_rows:
            uid = row["user_id"]
            preview_map.setdefault(uid, []).append(
                {
                    "filename": row["filename"],
                    "media_type": row["media_type"],
                    "has_thumb": bool(row["has_thumb"]),
                }
            )

        return [
            {**dict(u), "preview": preview_map.get(u["user_id"], [])}
            for u in users_rows
        ]

    def list_media(self, user_id: str) -> list[dict]:
        """Return metadata (no BLOB) for all files belonging to *user_id*."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT m.filename, m.media_type, m.tweet_id, t.text AS tweet_text
                FROM media m
                LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
                WHERE m.user_id = ?
                ORDER BY m.id
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_media_with_thumbs(self, user_id: str) -> list[dict]:
        """Return metadata for all files, with a ``has_thumb`` boolean flag."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT m.filename, m.media_type, m.tweet_id, t.text AS tweet_text,
                       CASE WHEN th.user_id IS NOT NULL THEN 1 ELSE 0 END AS has_thumb
                FROM media m
                LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
                LEFT JOIN thumbnails th
                       ON th.user_id = m.user_id AND th.filename = m.filename
                WHERE m.user_id = ?
                ORDER BY m.id
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def count_media(self, user_id: str, media_type: str = "") -> int:
        """Count media for a user, optionally filtered by normalized type ('image' or 'video')."""
        with self._conn() as conn:
            if media_type == "image":
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM media WHERE user_id=? AND media_type='photo'",
                    (user_id,),
                ).fetchone()
            elif media_type == "video":
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM media WHERE user_id=? AND media_type IN ('video','animated_gif')",
                    (user_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM media WHERE user_id=?",
                    (user_id,),
                ).fetchone()
        return int(row["n"]) if row else 0

    def list_media_paginated(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 200,
        media_type: str = "",
        order: str = "default",
    ) -> list[dict]:
        """Paginated media for a single user with thumbnail flag.

        *media_type* ∈ {'', 'image', 'video'} (empty = all)
        *order* ∈ {'default', 'desc', 'asc'} — default = insertion order (m.id DESC,
                  newest downloaded first); desc/asc sort by tweet_id (snowflake = chronological)
        """
        where = "WHERE m.user_id = ?"
        params: list = [user_id]
        if media_type == "image":
            where += " AND m.media_type = 'photo'"
        elif media_type == "video":
            where += " AND m.media_type IN ('video','animated_gif')"

        if order == "desc":
            order_sql = "CAST(m.tweet_id AS INTEGER) >> 22 DESC"
        elif order == "asc":
            order_sql = "CAST(m.tweet_id AS INTEGER) >> 22 ASC"
        else:
            order_sql = "m.id DESC"

        sql = f"""
            SELECT m.filename, m.media_type, m.tweet_id, t.text AS tweet_text,
                   CASE WHEN th.user_id IS NOT NULL THEN 1 ELSE 0 END AS has_thumb
            FROM media m
            LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
            LEFT JOIN thumbnails th
                   ON th.user_id = m.user_id AND th.filename = m.filename
            {where}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
        """
        params.extend([int(limit), int(offset)])
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def media_type_counts(self, user_id: str) -> dict:
        """Return {'image': N, 'video': N, 'total': N, 'has_dates': bool} for a user.

        Used by the detail view to populate filter tabs without loading all rows.
        """
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN media_type='photo' THEN 1 ELSE 0 END) AS img,
                    SUM(CASE WHEN media_type IN ('video','animated_gif') THEN 1 ELSE 0 END) AS vid,
                    COUNT(*) AS total,
                    SUM(CASE WHEN tweet_id IS NOT NULL AND tweet_id != '' THEN 1 ELSE 0 END) AS dated
                FROM media
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()
        if not row:
            return {"image": 0, "video": 0, "total": 0, "has_dates": False}
        return {
            "image": int(row["img"] or 0),
            "video": int(row["vid"] or 0),
            "total": int(row["total"] or 0),
            "has_dates": bool(row["dated"]),
        }

    def list_media_preview(self, user_id: str, limit: int = 6) -> list[dict]:
        """Return the first *limit* file metadata rows for use as card thumbnails."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT m.filename, m.media_type, m.tweet_id, t.text AS tweet_text,
                       CASE WHEN th.user_id IS NOT NULL THEN 1 ELSE 0 END AS has_thumb
                FROM media m
                LEFT JOIN tweets t ON t.tweet_id = m.tweet_id
                LEFT JOIN thumbnails th
                       ON th.user_id = m.user_id AND th.filename = m.filename
                WHERE m.user_id = ?
                ORDER BY m.id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_media_blob(self, user_id: str, filename: str) -> bytes | None:
        """Fetch the raw bytes for a single file, or None if not found."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT data FROM media WHERE user_id=? AND filename=?",
                (user_id, filename),
            ).fetchone()
        return bytes(row["data"]) if row else None

    def get_media_rowid_size(self, user_id: str, filename: str) -> tuple[int, int] | None:
        """Return ``(rowid, byte_size)`` for a media file, or None if not found.

        Used by the streaming server to send a file in chunks (via
        :meth:`read_media_chunk`) without loading the whole BLOB into memory.
        """
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, LENGTH(data) AS sz FROM media WHERE user_id=? AND filename=?",
                (user_id, filename),
            ).fetchone()
        return (row["id"], row["sz"]) if row else None

    def read_media_chunk(self, rowid: int, offset: int, length: int) -> bytes:
        """Read *length* bytes starting at *offset* from a media BLOB by rowid.

        Uses SQLite ``substr`` so only the requested slice is materialised — this
        works on every supported Python/SQLite version (no ``blobopen`` needed).
        """
        if length <= 0:
            return b""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT substr(data, ?, ?) AS chunk FROM media WHERE id=?",
                (offset + 1, length, rowid),  # substr is 1-indexed
            ).fetchone()
        if not row or row["chunk"] is None:
            return b""
        return bytes(row["chunk"])

    def delete_user(self, user_id: str) -> int:
        """Delete a user and all their media/thumbnails/embeddings. Returns media rows deleted."""
        with self._conn() as conn:
            if self._vec_available and self._vec_table_exists(conn):
                conn.execute(
                    "DELETE FROM vec_embeddings WHERE rowid IN (SELECT id FROM media WHERE user_id=?)",
                    (user_id,),
                )
            n = conn.execute("DELETE FROM media WHERE user_id=?", (user_id,)).rowcount
            conn.execute("DELETE FROM thumbnails WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM image_embeddings WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM users WHERE user_id=?", (user_id,))
        return n

    def delete_media(self, user_id: str, filename: str) -> bool:
        """Delete a single media item and its thumbnail/embedding. Returns True if deleted."""
        with self._conn() as conn:
            if self._vec_available and self._vec_table_exists(conn):
                conn.execute(
                    """
                    DELETE FROM vec_embeddings
                    WHERE rowid = (SELECT id FROM media WHERE user_id=? AND filename=?)
                    """,
                    (user_id, filename),
                )
            n = conn.execute(
                "DELETE FROM media WHERE user_id=? AND filename=?", (user_id, filename)
            ).rowcount
            conn.execute(
                "DELETE FROM thumbnails WHERE user_id=? AND filename=?", (user_id, filename)
            )
            conn.execute(
                "DELETE FROM image_embeddings WHERE user_id=? AND filename=?",
                (user_id, filename),
            )
        return n > 0

    # ------------------------------------------------------------------
    # Thumbnails
    # ------------------------------------------------------------------

    def has_thumb(self, user_id: str, filename: str) -> bool:
        """Return True if a thumbnail exists for this file."""
        with self._conn() as conn:
            return conn.execute(
                "SELECT 1 FROM thumbnails WHERE user_id=? AND filename=?",
                (user_id, filename),
            ).fetchone() is not None

    def save_thumb(self, user_id: str, filename: str, jpeg: bytes) -> None:
        """Store (or replace) a JPEG thumbnail."""
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO thumbnails (user_id, filename, data) VALUES (?,?,?)",
                (user_id, filename, jpeg),
            )

    def save_thumbs_batch(self, items: list[tuple[str, str, bytes]]) -> None:
        """Bulk-insert thumbnails: each item is (user_id, filename, jpeg_bytes)."""
        with self._conn() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO thumbnails (user_id, filename, data) VALUES (?,?,?)",
                items,
            )

    def get_thumb_blob(self, user_id: str, filename: str) -> bytes | None:
        """Fetch a thumbnail's JPEG bytes, or None if not found."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT data FROM thumbnails WHERE user_id=? AND filename=?",
                (user_id, filename),
            ).fetchone()
        return bytes(row["data"]) if row else None

    def stats(self) -> dict:
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM media").fetchone()[0]
            authors = conn.execute("SELECT COUNT(DISTINCT user_id) FROM media").fetchone()[0]
        return {"total_files": total, "unique_authors": authors}

    def estimate_reclaimable(self, progress=None) -> dict:
        """Estimate how much disk space VACUUM could reclaim, without running it.

        *progress* is an optional callable ``(step: str) -> None`` called at
        each sub-step so the caller can show a live status message.

        Returns ``{"db_size": int, "wal_size": int, "total_size": int,
        "page_size": int, "page_count": int, "freelist_count": int,
        "free_bytes": int, "fragmentation_pct": float, "table_count": int,
        "media_count": int}``.

        *free_bytes* is ``freelist_count * page_size`` — the bytes in pages
        that are allocated but no longer used (e.g. after DELETE).  VACUUM
        rebuilds the file so these pages are released.  *fragmentation_pct*
        is the ratio of free pages to total pages.

        Note: this is an *estimate* — a lower bound.  VACUUM may also reclaim
        slack from page interiors, overflow pages, and the -wal sidecar (merged
        via checkpoint), so the actual reclaimed space is often higher.
        """
        def _step(msg: str) -> None:
            if progress is not None:
                progress(msg)

        _step("读取页面元数据…")
        with self._conn() as conn:
            page_size = conn.execute("PRAGMA page_size").fetchone()[0]
            page_count = conn.execute("PRAGMA page_count").fetchone()[0]
            freelist_count = conn.execute("PRAGMA freelist_count").fetchone()[0]

        _step("统计表与记录数…")
        with self._conn() as conn:
            table_count = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
            ).fetchone()[0]
            media_row = conn.execute("SELECT COUNT(*) FROM media").fetchone()
            media_count = media_row[0] if media_row else 0

        _step("检查磁盘文件大小…")
        db_size = self._path.stat().st_size
        wal_size = 0
        for suffix in ("-wal", "-shm"):
            sidecar = self._path.with_suffix(self._path.suffix + suffix)
            if sidecar.exists():
                wal_size += sidecar.stat().st_size

        _step("计算碎片率…")
        free_bytes = freelist_count * page_size
        fragmentation_pct = round(freelist_count / page_count * 100, 1) if page_count else 0.0

        return {
            "db_size": db_size,
            "wal_size": wal_size,
            "total_size": db_size + wal_size,
            "page_size": page_size,
            "page_count": page_count,
            "freelist_count": freelist_count,
            "free_bytes": free_bytes,
            "fragmentation_pct": fragmentation_pct,
            "table_count": table_count,
            "media_count": media_count,
        }

    def checkpoint_wal(self) -> dict:
        """Run ``PRAGMA wal_checkpoint(TRUNCATE)`` to merge WAL into the main DB.

        This is a fast (usually < 1 second) operation that flushes the WAL
        sidecar into the main ``.db`` file and truncates ``-wal`` to zero.
        Use this instead of :meth:`vacuum` when there's no page fragmentation
        but the WAL file has grown large.
        """
        def _total_size() -> int:
            total = self._path.stat().st_size
            for suffix in ("-wal", "-shm"):
                sidecar = self._path.with_suffix(self._path.suffix + suffix)
                if sidecar.exists():
                    total += sidecar.stat().st_size
            return total

        before = _total_size()
        self.close_all()

        conn = sqlite3.connect(self._path, check_same_thread=False)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.commit()
        finally:
            conn.close()

        after = _total_size()

        for suffix in ("-wal", "-shm"):
            sidecar = self._path.with_suffix(self._path.suffix + suffix)
            try:
                if sidecar.exists() and sidecar.stat().st_size == 0:
                    sidecar.unlink()
            except OSError:
                pass

        return {"before": before, "after": after, "reclaimed": before - after}

    def vacuum(self, progress=None) -> dict:
        """Run VACUUM + ANALYZE to reclaim free space and update query stats.

        *progress* is an optional callable ``(step: str) -> None`` called at
        each sub-step (checkpoint, vacuum, analyze, cleanup) so the caller can
        show a live status message during the potentially long VACUUM.

        Returns ``{"before": int, "after": int, "reclaimed": int}`` with the
        total on-disk size (``.db`` + ``.db-wal`` + ``.db-shm``) before and
        after.

        ``VACUUM`` cannot run inside a transaction and requires no other
        connection to hold an active write lock.  We close all cached
        per-thread connections first, then open a fresh connection for the
        vacuum, then reset the thread-local so normal usage re-opens cleanly.
        """

        def _step(msg: str) -> None:
            if progress is not None:
                progress(msg)

        def _total_size() -> int:
            total = self._path.stat().st_size
            for suffix in ("-wal", "-shm"):
                sidecar = self._path.with_suffix(self._path.suffix + suffix)
                if sidecar.exists():
                    total += sidecar.stat().st_size
            return total

        before = _total_size()

        _step("关闭所有数据库连接…")
        # VACUUM needs exclusive access — close every cached connection first.
        self.close_all()

        conn = sqlite3.connect(self._path, check_same_thread=False)
        try:
            _step("合并 WAL 日志 (wal_checkpoint)…")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

            _step("重建数据库文件 (VACUUM)…")
            conn.execute("VACUUM")

            _step("更新查询统计 (ANALYZE)…")
            conn.execute("ANALYZE")
            conn.commit()
        finally:
            conn.close()

        _step("清理临时文件…")
        after = _total_size()

        # Remove empty -wal / -shm sidecars (TRUNCATE checkpoint should have
        # emptied -wal; -shm may linger).
        for suffix in ("-wal", "-shm"):
            sidecar = self._path.with_suffix(self._path.suffix + suffix)
            try:
                if sidecar.exists() and sidecar.stat().st_size == 0:
                    sidecar.unlink()
            except OSError:
                pass

        return {"before": before, "after": after, "reclaimed": before - after}

    def list_users_with_stats(self) -> list[dict]:
        """Return all users with detailed stats (file count, total bytes, type breakdown)."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT u.user_id, u.screen_name, u.display_name, u.avatar_url, u.bio,
                       u.followers_count, u.following_count, u.profile_cached_at,
                       COUNT(m.id) AS file_count,
                       COALESCE(SUM(LENGTH(m.data)), 0) AS total_bytes,
                       SUM(CASE WHEN m.media_type='photo' THEN 1 ELSE 0 END) AS photo_count,
                       SUM(CASE WHEN m.media_type='animated_gif' THEN 1 ELSE 0 END) AS gif_count,
                       SUM(CASE WHEN m.media_type='video' THEN 1 ELSE 0 END) AS video_count
                FROM users u
                JOIN media m ON m.user_id = u.user_id
                GROUP BY u.user_id
                ORDER BY total_bytes DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # KV state store (cursors, newest tweet IDs, pending queues)
    # These mirror DownloadDB.get/set/delete so a thin adapter can be used.
    # ------------------------------------------------------------------

    def get(self, key: str) -> str | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key=?", (key,)
            ).fetchone()
        return row["value"] if row else None

    def set(self, key: str, value: str | None) -> None:
        if value is None:
            with self._conn() as conn:
                conn.execute("DELETE FROM settings WHERE key=?", (key,))
        else:
            with self._conn() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)",
                    (key, value),
                )

    def delete(self, key: str) -> None:
        self.set(key, None)

    # ------------------------------------------------------------------
    # CLIP embeddings
    # ------------------------------------------------------------------

    def save_embedding(
        self,
        user_id: str,
        filename: str,
        embedding: bytes,
        dim: int | None = None,
        model: str | None = None,
    ) -> None:
        """Save a CLIP embedding and record its dimension (and optional model name).

        *dim* is inferred from the serialized float32 bytes if not provided.
        *model* is written to settings as ``clip_model`` when supplied, so the
        gallery can detect a model/dimension mismatch before searching.

        When sqlite-vec is available, the vector is also inserted into the
        ``vec_embeddings`` vec0 virtual table so similarity search can use the
        optimized KNN index instead of loading all embeddings into numpy.
        """
        if dim is None:
            dim = len(embedding) // 4
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO image_embeddings
                    (user_id, filename, embedding, dim)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, filename, embedding, dim),
            )
            if model:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    ("clip_model", model),
                )

            # Maintain the optional sqlite-vec index.
            if self._vec_available:
                row = conn.execute(
                    "SELECT id FROM media WHERE user_id=? AND filename=?",
                    (user_id, filename),
                ).fetchone()
                if row:
                    self._upsert_vec_embedding(conn, row["id"], embedding, dim)

    def _upsert_vec_embedding(
        self,
        conn: sqlite3.Connection,
        media_id: int,
        embedding: bytes,
        dim: int,
    ) -> None:
        """Keep the sqlite-vec vec0 index in sync with image_embeddings.

        This is a private helper used by :meth:`save_embedding` and
        :meth:`compute_missing_embeddings`.
        """
        if not self._vec_available:
            return
        vec_dim = self._vec_dim(conn)
        if vec_dim is None:
            vec_dim = dim
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('vec_dim', ?)",
                (str(vec_dim),),
            )
        if dim != vec_dim:
            return
        if not self._ensure_vec_table(conn, vec_dim):
            return
        conn.execute("DELETE FROM vec_embeddings WHERE rowid = ?", (media_id,))
        conn.execute(
            "INSERT INTO vec_embeddings(rowid, embedding) VALUES (?, ?)",
            (media_id, embedding),
        )

    def get_embedding_dim_stats(self) -> dict[int, int]:
        """Return a {dim: count} map of stored embedding dimensions."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(dim, CAST(LENGTH(embedding) / 4 AS INTEGER)) AS d,
                       COUNT(*) AS n
                FROM image_embeddings
                GROUP BY d
                ORDER BY n DESC
                """
            ).fetchall()
        return {int(r["d"]): int(r["n"]) for r in rows}

    def get_all_embeddings(self) -> list[dict]:
        """获取所有已存储的向量。返回 [{user_id, filename, embedding}]。"""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT user_id, filename, embedding FROM image_embeddings"
            ).fetchall()
        return [{"user_id": r["user_id"], "filename": r["filename"], "embedding": r["embedding"]} for r in rows]

    def get_all_embeddings_with_meta(
        self,
        dim: int | None = None,
    ) -> tuple[list[str], list[str], list[bytes], list[tuple[str, str]], list[int]]:
        """Fetch all embeddings plus their media metadata in a single pass.

        Returns parallel arrays:
          user_ids, filenames, embedding_blobs, meta[(media_type, tweet_id), ...], dims

        The metadata is joined in SQL so callers don't need a separate N+1
        query per result. Embeddings whose media row was deleted are skipped.

        If *dim* is given, only embeddings with that dimension are returned,
        which prevents matrix-shape mismatches when the query vector comes
        from a different CLIP model.
        """
        with self._conn() as conn:
            if dim is None:
                rows = conn.execute(
                    """
                    SELECT e.user_id, e.filename, e.embedding, e.dim,
                           m.media_type, m.tweet_id
                    FROM image_embeddings e
                    JOIN media m
                      ON m.user_id = e.user_id AND m.filename = e.filename
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT e.user_id, e.filename, e.embedding, e.dim,
                           m.media_type, m.tweet_id
                    FROM image_embeddings e
                    JOIN media m
                      ON m.user_id = e.user_id AND m.filename = e.filename
                    WHERE e.dim = ?
                    """,
                    (dim,),
                ).fetchall()
        user_ids = [r["user_id"] for r in rows]
        filenames = [r["filename"] for r in rows]
        embeddings = [r["embedding"] for r in rows]
        meta = [(r["media_type"], r["tweet_id"]) for r in rows]
        dims = [r["dim"] for r in rows]
        return user_ids, filenames, embeddings, meta, dims

    def count_missing_embeddings(self) -> int:
        """统计还有多少媒体（非视频）没有计算 CLIP 向量。"""
        with self._conn() as conn:
            row = conn.execute("""
                SELECT COUNT(*) AS n
                FROM media m
                LEFT JOIN image_embeddings e ON m.user_id = e.user_id AND m.filename = e.filename
                WHERE e.user_id IS NULL AND m.media_type != 'video'
            """).fetchone()
        return int(row["n"]) if row else 0

    def compute_missing_embeddings(self, progress=None) -> int:
        """Compute CLIP embeddings for all non-video media that lacks one.

        *progress* is an optional callable ``(msg: str) -> None`` for live
        status updates (e.g. SSE streaming).

        Returns the number of newly-stored embeddings. Each embedding's
        dimension is recorded alongside the blob so searches can validate
        matrix shapes later.
        """
        from .clip_encoder import MODEL_NAME, encode_image

        def _step(msg: str) -> None:
            if progress is not None:
                progress(msg)

        with self._conn() as conn:
            rows = conn.execute("""
                SELECT m.id, m.user_id, m.filename, m.data
                FROM media m
                LEFT JOIN image_embeddings e ON m.user_id = e.user_id AND m.filename = e.filename
                WHERE e.user_id IS NULL AND m.media_type != 'video'
            """).fetchall()

        total = len(rows)
        if total == 0:
            _step("所有图片已有向量，无需计算")
            return 0

        count = 0
        _step(f"开始计算向量，共 {total} 张图片…")
        for i, row in enumerate(rows):
            emb = encode_image(row["data"])
            if emb:
                dim = len(emb) // 4
                with self._conn() as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO image_embeddings
                            (user_id, filename, embedding, dim)
                        VALUES (?, ?, ?, ?)
                        """,
                        (row["user_id"], row["filename"], emb, dim),
                    )
                    conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                        ("clip_model", MODEL_NAME),
                    )
                    self._upsert_vec_embedding(conn, row["id"], emb, dim)
                count += 1
            if (i + 1) % 10 == 0 or i + 1 == total:
                _step(f"计算向量… {i + 1}/{total}（已完成 {count}）")
        _step(f"向量计算完成，共 {count} 项")
        return count

    def search_similar(
        self,
        query_vec: bytes,
        limit: int = 100,
    ) -> list[dict]:
        """Search for similar embeddings using the sqlite-vec vec0 index.

        Returns a list of result dicts with keys:
        ``user_id``, ``filename``, ``media_type``, ``tweet_id``, ``score``.

        Raises ``RuntimeError`` if sqlite-vec is unavailable or the query
        dimension does not match the index dimension.
        """
        if not self._vec_available:
            raise RuntimeError("sqlite-vec extension is not available")

        query_dim = len(query_vec) // 4
        with self._conn() as conn:
            vec_dim = self._vec_dim(conn)
            if vec_dim is None:
                raise RuntimeError("vec0 index dimension not set")
            if query_dim != vec_dim:
                raise RuntimeError(
                    f"vec0 dimension mismatch: query={query_dim}, index={vec_dim}"
                )
            if not self._ensure_vec_table(conn, vec_dim):
                raise RuntimeError("could not create vec0 index")

            rows = conn.execute(
                """
                SELECT m.user_id, m.filename, m.media_type, m.tweet_id, v.distance
                FROM vec_embeddings v
                JOIN media m ON m.id = v.rowid
                WHERE v.embedding MATCH ? AND k = ?
                ORDER BY v.distance
                """,
                (query_vec, limit),
            ).fetchall()

        return [
            {
                "user_id": r["user_id"],
                "filename": r["filename"],
                "media_type": r["media_type"],
                "tweet_id": r["tweet_id"],
                "score": round(1.0 - float(r["distance"]), 4),
            }
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Duplicate detection (SHA-256 + dHash)
    # ------------------------------------------------------------------

    def count_missing_hashes(self) -> dict:
        """Return ``{"sha256": int, "dhash": int}`` — counts of rows missing each hash."""
        with self._conn() as conn:
            sha = conn.execute(
                "SELECT COUNT(*) AS n FROM media WHERE sha256 IS NULL"
            ).fetchone()["n"]
            dh = conn.execute(
                "SELECT COUNT(*) AS n FROM media WHERE dhash IS NULL AND media_type='photo'"
            ).fetchone()["n"]
        return {"sha256": sha, "dhash": dh}

    def compute_hashes(self, progress=None) -> dict:
        """Compute SHA-256 (+ dHash for photos) for all media missing them.

        *progress* is an optional callable ``(msg: str) -> None`` for live status.

        Returns ``{"computed": int, "skipped": int}``.
        """
        from .phash import compute_dhash, compute_sha256

        def _step(msg: str) -> None:
            if progress is not None:
                progress(msg)

        _step("查询缺少哈希的媒体…")
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, media_type, data FROM media
                WHERE sha256 IS NULL OR (dhash IS NULL AND media_type = 'photo')
                """
            ).fetchall()

        if not rows:
            return {"computed": 0, "skipped": 0}

        computed = 0
        batch = 0
        total = len(rows)
        for i, row in enumerate(rows):
            rid = row["id"]
            media_type = row["media_type"]
            data = row["data"]

            need_dhash = media_type == "photo"

            updates: dict = {}
            # Always compute sha256 if missing — but we need to know which are missing.
            # The query above selects rows where sha256 IS NULL OR dhash IS NULL.
            # We'll compute both as needed; a separate quick query per row is wasteful,
            # so we compute unconditionally (sha256 is fast) and let UPDATE overwrite.
            sha = compute_sha256(data)
            updates["sha256"] = sha

            if need_dhash:
                dh = compute_dhash(data)
                if dh is not None:
                    # SQLite INTEGER is signed 64-bit; convert unsigned dHash
                    if dh >= (1 << 63):
                        dh -= (1 << 64)
                    updates["dhash"] = dh

            with self._conn() as conn:
                set_clauses = ", ".join(f"{k}=?" for k in updates)
                params = list(updates.values()) + [rid]
                conn.execute(f"UPDATE media SET {set_clauses} WHERE id=?", params)

            computed += 1
            batch += 1
            if batch >= 100:
                _step(f"计算哈希… {i + 1}/{total}")
                batch = 0

        _step(f"哈希计算完成，共 {computed} 项")
        return {"computed": computed, "skipped": 0}

    def find_exact_duplicates(self) -> list[dict]:
        """Find groups of media with identical SHA-256 hashes.

        Returns a list of group dicts, each containing:
        ``{"type": "exact", "sha256": str, "members": [{id, user_id, filename,
        tweet_id, screen_name, media_type, size, downloaded_at}], "deletable": int}``.

        The first member (oldest by downloaded_at) is the "keep" candidate;
        the rest are deletable. Groups are sorted by size (largest first).
        """
        with self._conn() as conn:
            # Find sha256 values with > 1 media row
            dup_hashes = conn.execute(
                """
                SELECT sha256, COUNT(*) AS cnt, SUM(LENGTH(data)) AS total_size
                FROM media
                WHERE sha256 IS NOT NULL
                GROUP BY sha256
                HAVING cnt > 1
                ORDER BY total_size DESC
                """
            ).fetchall()

            if not dup_hashes:
                return []

            groups = []
            for dh in dup_hashes:
                members = conn.execute(
                    """
                    SELECT m.id, m.user_id, m.filename, m.tweet_id, m.media_type,
                           m.downloaded_at, LENGTH(m.data) AS size,
                           u.screen_name, u.display_name
                    FROM media m
                    LEFT JOIN users u ON u.user_id = m.user_id
                    WHERE m.sha256 = ?
                    ORDER BY m.downloaded_at ASC, m.id ASC
                    """,
                    (dh["sha256"],),
                ).fetchall()
                groups.append({
                    "type": "exact",
                    "sha256": dh["sha256"],
                    "member_count": dh["cnt"],
                    "total_size": dh["total_size"],
                    "members": [dict(m) for m in members],
                    "deletable": dh["cnt"] - 1,
                })
        return groups

    def find_near_duplicates(self, threshold: int = 5) -> list[dict]:
        """Find groups of visually similar images via dHash + bucketing.

        Uses the high 12 bits of dHash as bucket keys to avoid O(N²) pairwise
        comparison. Adjacent buckets (±1) are also checked to catch 1-bit
        differences in the bucket prefix. Union-find merges transitive pairs.

        Returns same structure as :meth:`find_exact_duplicates` but with
        ``"type": "near"`` and a ``"distance"`` field on each group.
        """
        from .phash import _UnionFind, hamming_distance

        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.user_id, m.filename, m.tweet_id, m.media_type,
                       m.downloaded_at, LENGTH(m.data) AS size,
                       m.dhash, u.screen_name, u.display_name
                FROM media m
                LEFT JOIN users u ON u.user_id = m.user_id
                WHERE m.dhash IS NOT NULL
                ORDER BY m.downloaded_at ASC, m.id ASC
                """
            ).fetchall()

        if len(rows) < 2:
            return []

        # Bucket by top 12 bits
        BUCKET_BITS = 12
        BUCKET_MASK = (1 << BUCKET_BITS) - 1
        buckets: dict[int, list[dict]] = {}
        for r in rows:
            dh = r["dhash"]
            # Store dhash as unsigned for bucketing
            dh_unsigned = dh & 0xFFFFFFFFFFFFFFFF
            key = (dh_unsigned >> (64 - BUCKET_BITS)) & BUCKET_MASK
            buckets.setdefault(key, []).append(dict(r))

        uf = _UnionFind()
        pair_distances: dict[tuple[int, int], int] = {}

        for key, members in buckets.items():
            # Also check adjacent buckets (key-1, key+1)
            candidates = list(members)
            for adj_key in (key - 1, key + 1):
                if adj_key in buckets:
                    candidates.extend(buckets[adj_key])

            # Pairwise within candidates
            n = len(candidates)
            for i in range(n):
                for j in range(i + 1, n):
                    a, b = candidates[i], candidates[j]
                    if a["id"] == b["id"]:
                        continue
                    dist = hamming_distance(
                        a["dhash"] & 0xFFFFFFFFFFFFFFFF,
                        b["dhash"] & 0xFFFFFFFFFFFFFFFF,
                    )
                    if dist <= threshold:
                        uf.union(a["id"], b["id"])
                        pair = (min(a["id"], b["id"]), max(a["id"], b["id"]))
                        if pair not in pair_distances or dist < pair_distances[pair]:
                            pair_distances[pair] = dist

        groups_map = uf.groups()
        if not groups_map:
            return []

        # Build group output
        id_to_row = {r["id"]: dict(r) for r in rows}
        groups = []
        for root, member_ids in groups_map.items():
            if len(member_ids) < 2:
                continue  # singleton, not a duplicate group
            members = [id_to_row[mid] for mid in member_ids if mid in id_to_row]
            # Sort by downloaded_at ASC (oldest = keep candidate)
            members.sort(key=lambda m: (m.get("downloaded_at") or "", m["id"]))

            # Find the minimum distance in this group
            min_dist = threshold
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    pair = (min(members[i]["id"], members[j]["id"]),
                            max(members[i]["id"], members[j]["id"]))
                    if pair in pair_distances:
                        min_dist = min(min_dist, pair_distances[pair])

            total_size = sum(m["size"] for m in members)
            groups.append({
                "type": "near",
                "distance": min_dist,
                "member_count": len(members),
                "total_size": total_size,
                "members": members,
                "deletable": len(members) - 1,
            })

        groups.sort(key=lambda g: g["total_size"], reverse=True)
        return groups

    def find_semantic_duplicates(
        self,
        threshold: float = 0.95,
    ) -> list[dict]:
        """Find groups of semantically similar images via CLIP embeddings.

        This catches content duplicates that look different at the pixel level
        (different crops, watermarks, resolutions, compression artefacts) but
        are understood by the CLIP model as the same image.

        Returns same structure as :meth:`find_near_duplicates` but with
        ``"type": "semantic"`` and a ``"score"`` field on each group (the
        minimum similarity within the group).
        """
        import numpy as np

        from .phash import _UnionFind

        user_ids, filenames, embeddings, meta, dims = self.get_all_embeddings_with_meta()
        n = len(embeddings)
        if n < 2:
            return []

        # Stack embeddings into (N, D) matrix. All CLIP embeddings are L2-normalized,
        # so cosine similarity is just the dot product.
        matrix = np.stack([np.frombuffer(e, dtype=np.float32) for e in embeddings])
        uf = _UnionFind()

        # For small collections, one N×N matrix is fastest. For larger ones, scan
        # row by row so peak memory stays roughly O(N×D) instead of O(N²).
        BATCH = 2000
        if n <= BATCH:
            sim = matrix @ matrix.T
            np.fill_diagonal(sim, 0.0)
            pairs = np.argwhere(sim > threshold)
            for i, j in pairs:
                uf.union(int(i), int(j))
        else:
            for i in range(n):
                row_sim = matrix[i] @ matrix.T
                row_sim[i] = 0.0
                matches = np.where(row_sim > threshold)[0]
                for j in matches:
                    if j > i:
                        uf.union(int(i), int(j))

        groups_map = uf.groups()
        if not groups_map:
            return []

        # Collect indices that belong to multi-item groups.
        member_indices: list[int] = []
        seen_indices: set[int] = set()
        for root, members in groups_map.items():
            if len(members) < 2:
                continue
            for idx in members:
                idx = int(idx)
                if idx not in seen_indices:
                    seen_indices.add(idx)
                    member_indices.append(idx)

        if not member_indices:
            return []

        # Batch fetch media/user metadata for group members.
        pairs = [(user_ids[i], filenames[i]) for i in member_indices]
        values_sql = ",".join(f"({i}, ?, ?)" for i in range(len(pairs)))
        params = [v for pair in pairs for v in pair]
        with self._conn() as conn:
            rows = conn.execute(
                f"""
                WITH pairs(n, user_id, filename) AS (VALUES {values_sql})
                SELECT p.n, m.id, m.user_id, m.filename, m.tweet_id, m.media_type,
                       m.downloaded_at, LENGTH(m.data) AS size,
                       u.screen_name, u.display_name
                FROM pairs p
                LEFT JOIN media m ON m.user_id = p.user_id AND m.filename = p.filename
                LEFT JOIN users u ON u.user_id = p.user_id
                """,
                params,
            ).fetchall()

        index_to_row = {int(r["n"]): dict(r) for r in rows}

        groups: list[dict] = []
        for root, members in groups_map.items():
            if len(members) < 2:
                continue
            group_members: list[dict] = []
            for idx in members:
                row = index_to_row.get(int(idx))
                if row:
                    group_members.append(row)
            if len(group_members) < 2:
                continue
            group_members.sort(key=lambda m: (m.get("downloaded_at") or "", m["id"]))

            # Compute the minimum pairwise similarity in this group.
            idxs = [member_indices.index(int(idx)) for idx in members if int(idx) in index_to_row]
            if len(idxs) >= 2:
                sub = matrix[idxs]
                sub_sim = sub @ sub.T
                np.fill_diagonal(sub_sim, 1.0)
                min_score = round(float(sub_sim.min()), 4)
            else:
                min_score = 0.0

            total_size = sum(m.get("size") or 0 for m in group_members)
            groups.append({
                "type": "semantic",
                "distance": 0,
                "score": min_score,
                "member_count": len(group_members),
                "total_size": total_size,
                "members": group_members,
                "deletable": len(group_members) - 1,
            })

        groups.sort(key=lambda g: g["total_size"], reverse=True)
        return groups

    def get_duplicate_stats(self, threshold: int = 5) -> dict:
        """Return a summary of duplicate statistics without full group details."""
        with self._conn() as conn:
            total_media = conn.execute("SELECT COUNT(*) AS n FROM media").fetchone()["n"]
            with_sha = conn.execute(
                "SELECT COUNT(*) AS n FROM media WHERE sha256 IS NOT NULL"
            ).fetchone()["n"]
            with_dhash = conn.execute(
                "SELECT COUNT(*) AS n FROM media WHERE dhash IS NOT NULL"
            ).fetchone()["n"]
            with_embedding = conn.execute(
                "SELECT COUNT(*) AS n FROM image_embeddings"
            ).fetchone()["n"]

            exact_groups = conn.execute(
                """
                SELECT COUNT(*) AS n FROM (
                    SELECT sha256 FROM media
                    WHERE sha256 IS NOT NULL
                    GROUP BY sha256 HAVING COUNT(*) > 1
                )
                """
            ).fetchone()["n"]
            exact_items = conn.execute(
                """
                SELECT COUNT(*) AS n FROM media
                WHERE sha256 IN (
                    SELECT sha256 FROM media
                    WHERE sha256 IS NOT NULL
                    GROUP BY sha256 HAVING COUNT(*) > 1
                )
                """
            ).fetchone()["n"]

        near_groups = self.find_near_duplicates(threshold=threshold)
        semantic_groups = self.find_semantic_duplicates()

        return {
            "total_media": total_media,
            "with_sha256": with_sha,
            "with_dhash": with_dhash,
            "with_embedding": with_embedding,
            "exact_groups": exact_groups,
            "exact_items": exact_items,
            "exact_deletable": exact_items - exact_groups if exact_groups else 0,
            "near_groups": len(near_groups),
            "near_items": sum(g["member_count"] for g in near_groups),
            "near_deletable": sum(g["deletable"] for g in near_groups),
            "near_reclaimable": sum(g["total_size"] for g in near_groups),
            "semantic_groups": len(semantic_groups),
            "semantic_items": sum(g["member_count"] for g in semantic_groups),
            "semantic_deletable": sum(g["deletable"] for g in semantic_groups),
            "semantic_reclaimable": sum(g["total_size"] for g in semantic_groups),
        }

    def update_media_hashes(self, rowid: int, sha256: str, dhash: int | None) -> None:
        """Update the sha256/dhash columns for a single media row (used by downloader).

        *dhash* should be an unsigned 64-bit int; it is converted to SQLite's
        signed 64-bit representation internally.
        """
        if dhash is not None and dhash >= (1 << 63):
            dhash -= (1 << 64)
        with self._conn() as conn:
            if dhash is not None:
                conn.execute(
                    "UPDATE media SET sha256=?, dhash=? WHERE id=?",
                    (sha256, dhash, rowid),
                )
            else:
                conn.execute(
                    "UPDATE media SET sha256=? WHERE id=?",
                    (sha256, rowid),
                )

    def get_media_id(self, user_id: str, filename: str) -> int | None:
        """Return the rowid of a media row, or None if not found."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id FROM media WHERE user_id=? AND filename=?",
                (user_id, filename),
            ).fetchone()
        return row["id"] if row else None

    # ------------------------------------------------------------------
    # Merge
    # ------------------------------------------------------------------

    def merge_from(self, src_path: Path) -> dict[str, int]:
        """Merge all data from *src_path* into this store.

        Duplicate records (same tweet_id+filename for media, same user_id for
        users, same user_id+filename for thumbnails) are silently skipped so
        the destination DB is never overwritten.

        Returns a dict with counts of rows merged for each table.
        """
        src_path = Path(src_path)
        if not src_path.is_file():
            raise FileNotFoundError(f"Source DB not found: {src_path}")

        counts: dict[str, int] = {"users": 0, "media": 0, "thumbnails": 0, "settings": 0}

        src_conn = sqlite3.connect(src_path, check_same_thread=False)
        src_conn.row_factory = sqlite3.Row
        try:
            with self._conn() as dst:
                # users
                for row in src_conn.execute(
                    "SELECT user_id, screen_name, display_name, avatar_url, bio, "
                    "followers_count, following_count, profile_cached_at FROM users"
                ):
                    cur = dst.execute(
                        """
                        INSERT OR IGNORE INTO users
                            (user_id, screen_name, display_name, avatar_url, bio,
                             followers_count, following_count, profile_cached_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row["user_id"], row["screen_name"], row["display_name"],
                            row["avatar_url"], row["bio"],
                            row["followers_count"], row["following_count"], row["profile_cached_at"],
                        ),
                    )
                    counts["users"] += cur.rowcount

                # tweets
                for row in src_conn.execute("SELECT tweet_id, user_id, text, created_at FROM tweets"):
                    cur = dst.execute(
                        "INSERT OR IGNORE INTO tweets (tweet_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
                        (row["tweet_id"], row["user_id"], row["text"], row["created_at"]),
                    )
                    counts["tweets"] = counts.get("tweets", 0) + cur.rowcount

                # media
                for row in src_conn.execute(
                    "SELECT user_id, tweet_id, filename, media_type, url, data, downloaded_at FROM media"
                ):
                    cur = dst.execute(
                        """
                        INSERT OR IGNORE INTO media
                            (user_id, tweet_id, filename, media_type, url, data, downloaded_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row["user_id"],
                            row["tweet_id"],
                            row["filename"],
                            row["media_type"],
                            row["url"],
                            row["data"],
                            row["downloaded_at"],
                        ),
                    )
                    counts["media"] += cur.rowcount

                # thumbnails
                for row in src_conn.execute("SELECT user_id, filename, data FROM thumbnails"):
                    cur = dst.execute(
                        "INSERT OR IGNORE INTO thumbnails (user_id, filename, data) VALUES (?,?,?)",
                        (row["user_id"], row["filename"], row["data"]),
                    )
                    counts["thumbnails"] += cur.rowcount

                # settings
                for row in src_conn.execute("SELECT key, value FROM settings"):
                    cur = dst.execute(
                        "INSERT OR IGNORE INTO settings (key, value) VALUES (?,?)",
                        (row["key"], row["value"]),
                    )
                    counts["settings"] += cur.rowcount
        finally:
            src_conn.close()

        # INSERT OR IGNORE above skips duplicate rows, but the AFTER-INSERT
        # trigger that maintains user_stats only fires for actually-inserted
        # rows — so merged-in duplicates don't refresh stats, and the source
        # DB's insertion order may differ from the destination's. Rebuild
        # user_stats from scratch so counts/latest_at are always correct.
        self.rebuild_user_stats()

        return counts
