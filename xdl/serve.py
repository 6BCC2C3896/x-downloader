"""Built-in HTTP gallery server for the SQLite storage mode.

Usage:
    xdl serve <path>

<path> can be:
  - a .db file created by SQLiteStore → serves from the database
  - a directory containing an index.html → serves static files

The server opens the browser automatically after binding the port.
"""
from __future__ import annotations

import gzip as _gzip
import hashlib
import json as _json
import mimetypes
import queue as _queue
import subprocess as _subprocess
import sys as _sys
import threading as _threading
import urllib.parse
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING

from rich.console import Console

if TYPE_CHECKING:
    from .store import SQLiteStore

console = Console(legacy_windows=False)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_EXTRA_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

_MEDIA_CACHE_CONTROL = "public, max-age=86400, immutable"


# In-memory LRU cache for thumbnail blobs (avoids repeated SQLite reads).
# Each entry is ~10-30 KB; 2000 entries ≈ 40 MB max.
class _LRUCache:

    def __init__(self, maxsize: int = 2000) -> None:
        self._max = maxsize
        self._data: OrderedDict[str, bytes] = OrderedDict()

    def get(self, key: str) -> bytes | None:
        v = self._data.get(key)
        if v is not None:
            self._data.move_to_end(key)
        return v

    def put(self, key: str, val: bytes) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = val
        while len(self._data) > self._max:
            self._data.popitem(last=False)

_thumb_cache = _LRUCache()


def _guess_ctype(filename: str) -> str:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return _EXTRA_TYPES.get(ext) or mimetypes.guess_type(filename)[0] or "application/octet-stream"


def _etag_json(body: bytes) -> str:
    """Content-based ETag for JSON API responses."""
    h = hashlib.sha1(body, usedforsecurity=False).hexdigest()
    return f'"{h[:20]}"'


def _etag(user_id: str, filename: str) -> str:
    """Stable ETag for a stored media file (content is immutable once written)."""
    h = hashlib.sha1(
        f"{user_id}\x00{filename}".encode(), usedforsecurity=False
    ).hexdigest()
    return f'"{h[:20]}"'


# ---------------------------------------------------------------------------
# SQLite-backed handler
# ---------------------------------------------------------------------------

class _RangeMixin:
    """Mixin that adds HTTP Range-request support for binary media responses."""

    def _send(self, status: int, ctype: str, body: bytes, *, head_only: bool = False) -> None:
        self.send_response(status)  # type: ignore[attr-defined]
        self.send_header("Content-Type", ctype)  # type: ignore[attr-defined]
        self.send_header("Content-Length", str(len(body)))  # type: ignore[attr-defined]
        self.end_headers()  # type: ignore[attr-defined]
        if not head_only:
            self.wfile.write(body)  # type: ignore[attr-defined]

    def _send_json(self, body: bytes, *, head_only: bool = False, etag: str = "") -> None:
        """Send a JSON response, gzip-compressed when the client accepts it."""
        if etag and self.headers.get("If-None-Match") == etag:  # type: ignore[attr-defined]
            self.send_response(304)  # type: ignore[attr-defined]
            self.send_header("ETag", etag)  # type: ignore[attr-defined]
            self.send_header("Cache-Control", "no-cache")  # type: ignore[attr-defined]
            self.end_headers()  # type: ignore[attr-defined]
            return
        accept_enc = self.headers.get("Accept-Encoding", "")  # type: ignore[attr-defined]
        if "gzip" in accept_enc:
            payload = _gzip.compress(body, compresslevel=1)
            self.send_response(200)  # type: ignore[attr-defined]
            self.send_header("Content-Type", "application/json; charset=utf-8")  # type: ignore[attr-defined]
            self.send_header("Content-Encoding", "gzip")  # type: ignore[attr-defined]
            self.send_header("Content-Length", str(len(payload)))  # type: ignore[attr-defined]
            self.send_header("Vary", "Accept-Encoding")  # type: ignore[attr-defined]
            self.send_header("Cache-Control", "no-cache")  # type: ignore[attr-defined]
            if etag:
                self.send_header("ETag", etag)  # type: ignore[attr-defined]
            self.end_headers()  # type: ignore[attr-defined]
            if not head_only:
                self.wfile.write(payload)  # type: ignore[attr-defined]
        else:
            self.send_response(200)  # type: ignore[attr-defined]
            self.send_header("Content-Type", "application/json; charset=utf-8")  # type: ignore[attr-defined]
            self.send_header("Content-Length", str(len(body)))  # type: ignore[attr-defined]
            self.send_header("Cache-Control", "no-cache")  # type: ignore[attr-defined]
            if etag:
                self.send_header("ETag", etag)  # type: ignore[attr-defined]
            self.end_headers()  # type: ignore[attr-defined]
            if not head_only:
                self.wfile.write(body)  # type: ignore[attr-defined]

    def _send_media(self, ctype: str, data: bytes, *, head_only: bool = False, etag: str = "") -> None:
        """Send *data* with Content-Type *ctype*, honouring any Range header.

        Attaches ``Cache-Control`` and ``ETag`` headers so browsers cache the
        blob and avoid re-fetching it on every virtual-scroll cycle.
        """
        total = len(data)
        range_hdr = self.headers.get("Range", "")  # type: ignore[attr-defined]

        def _common(status: int, length: int, start: int = 0, end: int = -1) -> None:
            self.send_response(status)  # type: ignore[attr-defined]
            self.send_header("Content-Type", ctype)  # type: ignore[attr-defined]
            self.send_header("Content-Length", str(length))  # type: ignore[attr-defined]
            self.send_header("Accept-Ranges", "bytes")  # type: ignore[attr-defined]
            self.send_header("Cache-Control", _MEDIA_CACHE_CONTROL)  # type: ignore[attr-defined]
            if etag:
                self.send_header("ETag", etag)  # type: ignore[attr-defined]
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")  # type: ignore[attr-defined]
            self.end_headers()  # type: ignore[attr-defined]

        if range_hdr.startswith("bytes="):
            try:
                spec = range_hdr[6:].split(",")[0].strip()
                start_s, end_s = spec.split("-", 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else total - 1
                end = min(end, total - 1)
                chunk = data[start : end + 1]
                _common(206, len(chunk), start, end)
                if not head_only:
                    self.wfile.write(chunk)  # type: ignore[attr-defined]
                return
            except (ValueError, IndexError):
                pass  # fall through to full response

        _common(200, total)
        if not head_only:
            self.wfile.write(data)  # type: ignore[attr-defined]

    def _send_media_stream(
        self,
        ctype: str,
        total: int,
        read_chunk,
        *,
        head_only: bool = False,
        etag: str = "",
        chunk_size: int = 1 << 20,
    ) -> None:
        """Like :meth:`_send_media` but streams the body in chunks.

        *read_chunk(offset, length)* returns up to *length* bytes from the
        media starting at *offset*, so large videos never get fully loaded
        into memory — only ``chunk_size`` bytes are held at a time.
        """
        range_hdr = self.headers.get("Range", "")  # type: ignore[attr-defined]

        def _common(status: int, length: int, start: int = 0, end: int = -1) -> None:
            self.send_response(status)  # type: ignore[attr-defined]
            self.send_header("Content-Type", ctype)  # type: ignore[attr-defined]
            self.send_header("Content-Length", str(length))  # type: ignore[attr-defined]
            self.send_header("Accept-Ranges", "bytes")  # type: ignore[attr-defined]
            self.send_header("Cache-Control", _MEDIA_CACHE_CONTROL)  # type: ignore[attr-defined]
            if etag:
                self.send_header("ETag", etag)  # type: ignore[attr-defined]
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")  # type: ignore[attr-defined]
            self.end_headers()  # type: ignore[attr-defined]

        def _pump(start: int, length: int) -> None:
            remaining = length
            pos = start
            while remaining > 0:
                buf = read_chunk(pos, min(chunk_size, remaining))
                if not buf:
                    break
                try:
                    self.wfile.write(buf)  # type: ignore[attr-defined]
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    # Browsers routinely abort Range requests (seeking, etc.)
                    break
                pos += len(buf)
                remaining -= len(buf)

        if range_hdr.startswith("bytes="):
            try:
                spec = range_hdr[6:].split(",")[0].strip()
                start_s, end_s = spec.split("-", 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else total - 1
                end = min(end, total - 1)
                if start > end or start < 0:
                    raise ValueError
                length = end - start + 1
                _common(206, length, start, end)
                if not head_only:
                    _pump(start, length)
                return
            except (ValueError, IndexError):
                pass  # fall through to full response

        _common(200, total)
        if not head_only:
            _pump(0, total)


class _SQLiteHandler(_RangeMixin, BaseHTTPRequestHandler):
    """HTTP handler that serves gallery HTML and BLOB data from a SQLiteStore."""

    store: "SQLiteStore"  # injected by _make_sqlite_handler()

    def log_message(self, fmt: str, *args) -> None:  # type: ignore[override]
        pass  # suppress default request logging

    def do_GET(self) -> None:  # noqa: N802
        self._handle(head_only=False)

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle(head_only=True)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        parts = path.strip("/").split("/")
        store = self.__class__.store
        if parts[:2] == ["api", "user"] and len(parts) == 3:
            n = store.delete_user(parts[2])
            self._send(200, "application/json", f'{{"deleted":{n}}}'.encode())
        elif parts[:2] == ["api", "media"] and len(parts) == 4:
            ok = store.delete_media(parts[2], parts[3])
            if ok:
                cache_key = parts[2] + "\x00" + parts[3]
                _thumb_cache.get(cache_key)  # touch to track, then evict
                if cache_key in _thumb_cache._data:
                    del _thumb_cache._data[cache_key]
            self._send(200, "application/json", f'{{"ok":{"true" if ok else "false"}}}'.encode())
        elif path == "/api/dedupe":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b'{}'
            try:
                data = _json.loads(body)
            except Exception:
                self._send(400, "application/json", b'{"error":"bad json"}')
                return
            items = data.get("items", [])
            deleted = 0
            for it in items:
                uid = it.get("uid", "")
                fname = it.get("filename", "")
                if uid and fname and store.delete_media(uid, fname):
                    cache_key = uid + "\x00" + fname
                    if cache_key in _thumb_cache._data:
                        del _thumb_cache._data[cache_key]
                    deleted += 1
            self._send(200, "application/json", f'{{"deleted":{deleted}}}'.encode())
        else:
            self._send(404, "text/plain", b"Not found")

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path == "/api/favorites":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b"{}"
            self.__class__.store.set("gallery_favorites_v1", body.decode("utf-8"))
            self._send(200, "application/json", b'{"ok":true}')
        elif path == "/api/settings":
            self._serve_api_settings_put()
        else:
            self._send(404, "text/plain", b"Not found")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path == "/api/task/start":
            self._handle_task_start()
        elif path == "/api/search-image":
            self._serve_api_search_image(head_only=False)
        else:
            self._send(404, "text/plain", b"Not found")

    def _handle(self, head_only: bool = False) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path in ("/", "/index.html"):
            self._serve_gallery(head_only)
        elif path.startswith("/assets/"):
            self._serve_static_asset(path[len("/assets/"):], head_only)
        elif path == "/api/users":
            self._serve_api_users(head_only)
        elif path.startswith("/api/user/"):
            self._serve_api_user(path[len("/api/user/"):].strip("/"), head_only)
        elif path == "/api/favorites":
            self._serve_api_favorites(head_only)
        elif path == "/api/task/status":
            self._serve_api_task_status()
        elif path == "/api/task/stream":
            self._serve_api_task_stream()
        elif path.startswith("/api/media-meta/"):
            self._serve_api_media_meta(
                urllib.parse.unquote(path[len("/api/media-meta/"):].strip("/")),
                head_only,
            )
        elif path.startswith("/api/media/"):
            self._serve_api_media(path[len("/api/media/"):], head_only)
        elif path.startswith("/media/"):
            self._serve_media(path[len("/media/"):], head_only)
        elif path.startswith("/thumb/"):
            self._serve_thumb(path[len("/thumb/"):], head_only)
        elif path == "/api/search":
            self._serve_api_search(head_only)
        elif path == "/api/search-image":
            self._serve_api_search_image(head_only)
        elif path == "/api/compute-embeddings":
            self._serve_api_compute_embeddings(head_only)
        elif path == "/api/compute-embeddings/stream":
            self._serve_api_compute_embeddings_stream()
        elif path == "/api/warmup-model":
            self._serve_api_warmup_model(head_only)
        elif path == "/api/dedupe/stats":
            self._serve_api_dedupe_stats(head_only)
        elif path == "/api/dedupe/exact":
            self._serve_api_dedupe_exact(head_only)
        elif path == "/api/dedupe/near":
            self._serve_api_dedupe_near(head_only)
        elif path == "/api/dedupe/semantic":
            self._serve_api_dedupe_semantic(head_only)
        elif path == "/api/tweets":
            self._serve_api_tweets(head_only)
        elif path == "/api/settings":
            self._serve_api_settings(head_only)
        else:
            self._send(404, "text/plain", b"Not found")

    def _serve_gallery(self, head_only: bool = False) -> None:
        from importlib import resources as _resources
        dist_index = _resources.files("xdl") / "static" / "dist" / "index.html"
        if dist_index.is_file():
            html = dist_index.read_text(encoding="utf-8")
            self._send(200, "text/html; charset=utf-8", html.encode("utf-8"), head_only=head_only)
        else:
            # Vue build is missing — show an actionable error instead of crashing
            html = (
                "<!DOCTYPE html><meta charset=utf-8><title>X Gallery</title>"
                "<body style=background:#000;color:#E8E0D0;font-family:sans-serif;padding:2em>"
                "<h2>Gallery frontend not found</h2>"
                "<p>Run <code>cd frontend && npm install && npm run build</code> "
                "then copy <code>frontend/dist/*</code> to <code>xdl/static/dist/</code>.</p>"
                "</body>"
            )
            self._send(200, "text/html; charset=utf-8", html.encode("utf-8"), head_only=head_only)

    def _serve_static_asset(self, name: str, head_only: bool = False) -> None:
        from importlib import resources as _resources
        f = _resources.files("xdl") / "static" / "dist" / "assets" / name
        if not f.is_file():
            self._send(404, "text/plain", b"Not found")
            return
        data = f.read_bytes()
        ctype = _guess_ctype(name)
        self._send(200, ctype, data, head_only=head_only)

    def _serve_api_users(self, head_only: bool = False) -> None:
        import json as _json
        store = self.__class__.store
        # Parse query string for pagination, sort, search
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        def _q(name: str, default: str = "") -> str:
            v = qs.get(name, [default])
            return (v[0] if v else default) or default
        try:
            offset = max(0, int(_q("offset", "0")))
        except (ValueError, TypeError):
            offset = 0
        try:
            limit = int(_q("limit", "0"))
        except (ValueError, TypeError):
            limit = 0
        sort = _q("sort", "name")
        if sort not in ("name", "count", "recent"):
            sort = "name"
        query = _q("q", "").strip()
        include_empty = _q("include_empty", "") == "1"

        # Paginated mode: limit > 0 → return {users, total, offset, limit}
        if limit > 0:
            limit = min(limit, 500)  # hard cap
            if include_empty:
                all_users = store.list_all_users()
                if query:
                    q = query.lower()
                    all_users = [
                        u for u in all_users
                        if q in (u["display_name"] or "").lower()
                        or q in (u["screen_name"] or "").lower()
                        or q in u["user_id"].lower()
                    ]
                if sort == "count":
                    all_users.sort(key=lambda u: (-u["media_count"], (u["display_name"] or "").lower(), (u["screen_name"] or "").lower()))
                elif sort == "recent":
                    all_users.sort(key=lambda u: (u.get("latest_at") or "", (u["display_name"] or "").lower()), reverse=True)
                else:
                    all_users.sort(key=lambda u: (u["display_name"] or u["screen_name"] or u["user_id"]).lower())
                total = len(all_users)
                users = all_users[offset:offset + limit]
            else:
                users = store.list_users_paginated(
                    offset=offset, limit=limit, sort=sort, query=query
                )
                total = store.count_users(query=query)
            result_users = []
            for u in users:
                preview = [
                    {
                        "f": m["filename"],
                        "t": "video" if m["media_type"] in ("video", "animated_gif") else "image",
                        "ht": int(m["has_thumb"]),
                    }
                    for m in u.get("preview", [])
                ]
                result_users.append({
                    "uid": u["user_id"],
                    "display": u["display_name"] or u["screen_name"] or u["user_id"],
                    "screen": u["screen_name"] or "",
                    "avatar_url": u.get("avatar_url") or "",
                    "bio": u.get("bio") or "",
                    "followers_count": u.get("followers_count") or 0,
                    "following_count": u.get("following_count") or 0,
                    "count": u["media_count"],
                    "latest": u.get("latest_at") or "",
                    "preview": preview,
                })
            body = _json.dumps(
                {"users": result_users, "total": total, "offset": offset, "limit": limit},
                separators=(",", ":"),
            ).encode("utf-8")
            tag = _etag_json(body)
            self._send_json(body, head_only=head_only, etag=tag)
            return

        # Legacy mode (no pagination): return flat list — kept for backward compat
        result = []
        for u in store.list_users_with_previews():
            preview = [
                {
                    "f": m["filename"],
                    "t": "video" if m["media_type"] in ("video", "animated_gif") else "image",
                    "ht": int(m["has_thumb"]),
                }
                for m in u["preview"]
            ]
            result.append({
                "uid": u["user_id"],
                "display": u["display_name"] or u["screen_name"] or u["user_id"],
                "screen": u["screen_name"] or "",
                "avatar_url": u.get("avatar_url") or "",
                "bio": u.get("bio") or "",
                "followers_count": u.get("followers_count") or 0,
                "following_count": u.get("following_count") or 0,
                "count": u["media_count"],
                "latest": u.get("latest_at") or "",
                "preview": preview,
            })
        body = _json.dumps(result, separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_user(self, uid: str, head_only: bool = False) -> None:
        import json as _json
        if not uid:
            self._send(400, "text/plain", b"Missing user_id")
            return
        store = self.__class__.store
        u = store.get_user(uid)
        if not u:
            self._send(404, "application/json", b'{"error":"user not found"}')
            return
        body = _json.dumps(
            {
                "uid": u["user_id"],
                "display": u["display_name"] or u["screen_name"] or u["user_id"],
                "screen": u["screen_name"] or "",
                "avatar_url": u.get("avatar_url") or "",
                "bio": u.get("bio") or "",
                "followers_count": u.get("followers_count") or 0,
                "following_count": u.get("following_count") or 0,
            },
            separators=(",", ":"),
        ).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_favorites(self, head_only: bool = False) -> None:
        raw = self.__class__.store.get("gallery_favorites_v1") or "{}"
        self._send_json(raw.encode("utf-8"), head_only=head_only)

    # ------------------------------------------------------------------
    # Task (download/update) endpoints
    # ------------------------------------------------------------------

    def _handle_task_start(self) -> None:
        cls = self.__class__
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b"{}"
        try:
            data = _json.loads(body)
        except Exception:
            self._send(400, "application/json", b'{"error":"bad json"}')
            return

        with cls._task_lock:
            if cls._task["running"]:
                self._send(409, "application/json", b'{"error":"task already running"}')
                return

        cmd = data.get("cmd", "")
        db_path = str(cls.store._path)
        args = data.get("args", {})

        # Build subprocess argv
        try:
            argv = _build_task_argv(cmd, db_path, args)
        except ValueError as exc:
            err = _json.dumps({"error": str(exc)}).encode()
            self._send(400, "application/json", err)
            return

        env = {**__import__("os").environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
        proc = _subprocess.Popen(
            argv,
            stdout=_subprocess.PIPE,
            stderr=_subprocess.STDOUT,
            env=env,
        )

        with cls._task_lock:
            cls._task.update({
                "proc": proc,
                "running": True,
                "exit_code": None,
                "log": [],
                "subs": [],
            })

        _threading.Thread(
            target=_task_reader,
            args=(proc, cls._task, cls._task_lock),
            daemon=True,
        ).start()

        self._send(200, "application/json", b'{"ok":true}')

    def _serve_api_task_status(self) -> None:
        cls = self.__class__
        with cls._task_lock:
            running = cls._task["running"]
            exit_code = cls._task["exit_code"]
        body = _json.dumps({"running": running, "exit_code": exit_code}, separators=(",", ":")).encode()
        self._send(200, "application/json", body)

    def _serve_api_task_stream(self) -> None:
        cls = self.__class__
        q: _queue.Queue = _queue.Queue()

        # Replay existing log lines first, then subscribe
        with cls._task_lock:
            backlog = list(cls._task["log"])
            already_done = not cls._task["running"] and cls._task["exit_code"] is not None
            exit_code = cls._task["exit_code"]
            if not already_done:
                cls._task["subs"].append(q)

        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()

            def write_sse(event: str | None, data: str) -> bool:
                try:
                    chunk = ""
                    if event:
                        chunk += f"event: {event}\n"
                    chunk += f"data: {data}\n\n"
                    self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
                    return True
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return False

            for line in backlog:
                if not write_sse(None, line):
                    return

            if already_done:
                write_sse("done", _json.dumps({"exit": exit_code}, separators=(",", ":")))
                return

            while True:
                try:
                    kind, val = q.get(timeout=15)
                except _queue.Empty:
                    if not write_sse("ping", ""):
                        break
                    continue
                if kind == "log":
                    if not write_sse(None, val):
                        break
                elif kind == "done":
                    write_sse("done", _json.dumps({"exit": val}, separators=(",", ":")))
                    break
        finally:
            with cls._task_lock:
                try:
                    cls._task["subs"].remove(q)
                except ValueError:
                    pass


    def _serve_api_media(self, tail: str, head_only: bool = False) -> None:
        import json as _json
        # Parse path + query: tail looks like "{uid}" with optional ?offset=&limit=&type=&order=
        parsed = urllib.parse.urlparse(self.path)
        uid = urllib.parse.unquote(parsed.path[len("/api/media/"):].strip("/"))
        if not uid:
            self._send(400, "text/plain", b"Missing user_id")
            return
        qs = urllib.parse.parse_qs(parsed.query)
        def _q(name: str, default: str = "") -> str:
            v = qs.get(name, [default])
            return (v[0] if v else default) or default
        try:
            offset = max(0, int(_q("offset", "0")))
        except (ValueError, TypeError):
            offset = 0
        try:
            limit = int(_q("limit", "0"))
        except (ValueError, TypeError):
            limit = 0
        media_type = _q("type", "")
        if media_type not in ("", "image", "video"):
            media_type = ""
        order = _q("order", "default")
        if order not in ("default", "desc", "asc"):
            order = "default"

        store = self.__class__.store
        from .gallery import _snowflake_ms

        def _serialize(rows: list[dict]) -> list[dict]:
            out = []
            for m in rows:
                t_norm = "video" if m["media_type"] in ("video", "animated_gif") else "image"
                ts = _snowflake_ms(m["tweet_id"]) if m.get("tweet_id") else 0
                item: dict = {"f": m["filename"], "t": t_norm}
                if ts:
                    item["ts"] = ts
                if m.get("tweet_id"):
                    item["tid"] = m["tweet_id"]
                if m.get("tweet_text"):
                    item["txt"] = m["tweet_text"]
                if m["has_thumb"]:
                    item["ht"] = 1
                out.append(item)
            return out

        # Paginated mode
        if limit > 0:
            limit = min(limit, 1000)
            rows = store.list_media_paginated(
                uid, offset=offset, limit=limit, media_type=media_type, order=order,
            )
            total = store.count_media(uid, media_type=media_type)
            body = _json.dumps(
                {"items": _serialize(rows), "total": total, "offset": offset, "limit": limit},
                separators=(",", ":"),
            ).encode("utf-8")
            tag = _etag_json(body)
            self._send_json(body, head_only=head_only, etag=tag)
            return

        # Legacy mode (full list) — kept for backward compat
        rows = store.list_media_with_thumbs(uid)
        body = _json.dumps(_serialize(rows), separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_media_meta(self, uid: str, head_only: bool = False) -> None:
        """Return aggregate counts for a user's media (used to populate filter tabs)."""
        if not uid:
            self._send(400, "text/plain", b"Missing user_id")
            return
        store = self.__class__.store
        meta = store.media_type_counts(uid)
        body = _json.dumps(meta, separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_media(self, tail: str, head_only: bool = False) -> None:
        """Serve ``/media/{user_id}/{filename}`` from the database."""
        parts = tail.split("/", 1)
        if len(parts) != 2:
            self._send(400, "text/plain", b"Bad media path")
            return
        user_id, filename = parts
        tag = _etag(user_id, filename)
        if self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", _MEDIA_CACHE_CONTROL)
            self.end_headers()
            return
        data = self.__class__.store.get_media_rowid_size(user_id, filename)
        if not data:
            self._send(404, "text/plain", b"Not found")
            return
        rowid, size = data
        ctype = _guess_ctype(filename)
        store = self.__class__.store
        self._send_media_stream(
            ctype,
            size,
            lambda off, ln: store.read_media_chunk(rowid, off, ln),
            head_only=head_only,
            etag=tag,
        )

    def _serve_thumb(self, tail: str, head_only: bool = False) -> None:
        """Serve ``/thumb/{user_id}/{filename}`` — a pre-generated JPEG thumbnail."""
        parts = tail.split("/", 1)
        if len(parts) != 2:
            self._send(400, "text/plain", b"Bad thumb path")
            return
        user_id, filename = parts
        tag = _etag(user_id, filename)
        if self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", _MEDIA_CACHE_CONTROL)
            self.end_headers()
            return
        cache_key = user_id + "\x00" + filename
        data = _thumb_cache.get(cache_key)
        if data is None:
            data = self.__class__.store.get_thumb_blob(user_id, filename)
            if not data:
                self._send(404, "text/plain", b"Not found")
                return
            _thumb_cache.put(cache_key, data)
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", _MEDIA_CACHE_CONTROL)
        self.send_header("ETag", tag)
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    # ------------------------------------------------------------------
    # Search endpoints (CLIP vector search)
    # ------------------------------------------------------------------

    def _run_vector_search(self, query_vec: bytes, limit: int) -> list[dict]:
        """Return top-*limit* similar embeddings for *query_vec*.

        Uses the sqlite-vec vec0 index when available; otherwise falls back to
        a full numpy matrix multiplication. Result dicts contain:
        ``user_id``, ``filename``, ``media_type``, ``tweet_id``, ``score``.
        """
        store = self.__class__.store
        try:
            return store.search_similar(query_vec, limit=limit)
        except Exception:
            pass

        # Fallback: brute-force numpy search (no sqlite-vec or dim mismatch).
        import numpy as np

        from .clip_encoder import cosine_similarity_batch

        query_dim = len(query_vec) // 4
        user_ids, filenames, embeddings, meta, dims = store.get_all_embeddings_with_meta(dim=query_dim)
        if not embeddings:
            return []

        scores = cosine_similarity_batch(query_vec, embeddings)
        order = np.argsort(-scores)[:limit]
        return [
            {
                "user_id": user_ids[i],
                "filename": filenames[i],
                "media_type": meta[i][0],
                "tweet_id": meta[i][1],
                "score": float(scores[i]),
            }
            for i in order
        ]

    def _build_search_items(self, results: list[dict]) -> list[dict]:
        """Convert raw search results into the API response item shape."""
        from .gallery import _snowflake_ms
        items = []
        for r in results:
            media_type = r["media_type"]
            tweet_id = r["tweet_id"]
            t_norm = "video" if media_type in ("video", "animated_gif") else "image"
            ts = _snowflake_ms(tweet_id) if tweet_id else 0
            item = {
                "f": r["filename"],
                "t": t_norm,
                "uid": r["user_id"],
                "score": round(float(r["score"]), 4),
            }
            if ts:
                item["ts"] = ts
            if tweet_id:
                item["tid"] = tweet_id
            items.append(item)
        return items

    def _serve_api_search(self, head_only: bool = False) -> None:
        """文本搜索 — 用 CLIP 编码文本，与所有向量做余弦相似度排序。"""
        from ._helpers import _validated_config
        if not _validated_config().get("vector_mode"):
            self._send(400, "application/json", b'{"error":"vector_mode not enabled in config"}')
            return

        try:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q", [""])[0] or "").strip()
            limit_s = qs.get("limit", ["100"])[0]
            try:
                limit = min(int(limit_s), 500)
            except ValueError:
                limit = 100

            if not q:
                self._send_json(b'{"items":[]}', head_only=head_only)
                return

            store = self.__class__.store
            from concurrent.futures import ThreadPoolExecutor

            from .clip_encoder import encode_text

            # CLIP text encoding is CPU-bound (100ms–1s) — run in a thread so
            # the single-threaded http.server can still serve other requests.
            with ThreadPoolExecutor(max_workers=1) as ex:
                query_vec = ex.submit(encode_text, q).result()

            results = self._run_vector_search(query_vec, limit)
            if not results:
                stats = store.get_embedding_dim_stats()
                query_dim = len(query_vec) // 4
                msg = (
                    f"No embeddings with dimension {query_dim} found. "
                    f"Stored dimensions: {stats}. "
                    "Run 'xdl compute-embeddings <db>' if embeddings are missing or outdated."
                )
                err = _json.dumps({"error": msg, "query": q}, separators=(",", ":")).encode("utf-8")
                self._send(404, "application/json", err)
                return

            items = self._build_search_items(results)
            body = _json.dumps({"items": items, "query": q}, separators=(",", ":")).encode("utf-8")
            tag = _etag_json(body)
            self._send_json(body, head_only=head_only, etag=tag)
        except Exception as exc:
            try:
                err = _json.dumps({"error": str(exc)}).encode()
                self._send(500, "application/json", err)
            except Exception:
                pass

    def _serve_api_search_image(self, head_only: bool = False) -> None:
        """以图搜图 — 用 CLIP 编码上传图片，与所有向量做余弦相似度排序。"""
        from ._helpers import _validated_config
        if not _validated_config().get("vector_mode"):
            self._send(400, "application/json", b'{"error":"vector_mode not enabled in config"}')
            return

        try:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            limit_s = qs.get("limit", ["100"])[0]
            try:
                limit = min(int(limit_s), 500)
            except ValueError:
                limit = 100

            length = int(self.headers.get("Content-Length", 0))
            if length == 0:
                self._send(400, "application/json", b'{"error":"no image data"}')
                return

            raw = self.rfile.read(length)
            store = self.__class__.store
            from concurrent.futures import ThreadPoolExecutor

            from .clip_encoder import encode_image

            # CLIP image encoding is CPU-bound — run in a thread so the
            # single-threaded http.server can still serve other requests.
            with ThreadPoolExecutor(max_workers=1) as ex:
                query_vec = ex.submit(encode_image, raw).result()
            if not query_vec:
                self._send(400, "application/json", b'{"error":"could not encode image"}')
                return

            results = self._run_vector_search(query_vec, limit)
            if not results:
                stats = store.get_embedding_dim_stats()
                query_dim = len(query_vec) // 4
                msg = (
                    f"No embeddings with dimension {query_dim} found. "
                    f"Stored dimensions: {stats}. "
                    "Run 'xdl compute-embeddings <db>' if embeddings are missing or outdated."
                )
                err = _json.dumps({"error": msg}, separators=(",", ":")).encode("utf-8")
                self._send(404, "application/json", err)
                return

            items = self._build_search_items(results)
            body = _json.dumps({"items": items}, separators=(",", ":")).encode("utf-8")
            tag = _etag_json(body)
            self._send_json(body, head_only=head_only, etag=tag)
        except Exception as exc:
            try:
                err = _json.dumps({"error": str(exc)}).encode()
                self._send(500, "application/json", err)
            except Exception:
                pass

    def _serve_api_compute_embeddings(self, head_only: bool = False) -> None:
        """为所有未计算向量的图片计算 CLIP 向量。"""
        store = self.__class__.store
        count = store.compute_missing_embeddings()
        body = _json.dumps({"computed": count}, separators=(",", ":")).encode()
        self._send_json(body, head_only=head_only)

    def _serve_api_compute_embeddings_stream(self) -> None:
        """Stream embedding computation progress via Server-Sent Events."""
        from ._helpers import _validated_config

        if not _validated_config().get("vector_mode"):
            self._send(400, "application/json", b'{"error":"vector_mode not enabled"}')
            return
        try:
            import sentence_transformers  # noqa: F401
        except ImportError:
            self._send(
                400, "application/json",
                b'{"error":"AI extras not installed. Run: pip install -e \\".[ai]\\""}',
            )
            return

        store = self.__class__.store
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def write_sse(event: str | None, data: str) -> bool:
            try:
                chunk = ""
                if event:
                    chunk += f"event: {event}\n"
                chunk += f"data: {data}\n\n"
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                return False

        def progress(msg: str) -> None:
            write_sse("progress", msg)

        try:
            count = store.compute_missing_embeddings(progress=progress)
            write_sse("done", _json.dumps({"computed": count}))
        except Exception as exc:
            write_sse("error", str(exc))

    def _serve_api_warmup_model(self, head_only: bool = False) -> None:
        """预热 CLIP 模型（首次加载约需几秒）。"""
        from ._helpers import _validated_config
        if not _validated_config().get("vector_mode"):
            body = _json.dumps({"status": "disabled"}, separators=(",", ":")).encode()
            self._send_json(body, head_only=head_only)
            return
        # Check AI extras availability without loading the model.
        try:
            import sentence_transformers  # noqa: F401
        except ImportError:
            body = _json.dumps(
                {"status": "not_installed", "message": "pip install -e \\\".[ai]\\\""},
                separators=(",", ":"),
            ).encode()
            self._send_json(body, head_only=head_only)
            return
        from .clip_encoder import encode_text
        encode_text("预热")
        body = _json.dumps({"status": "ready"}, separators=(",", ":")).encode()
        self._send_json(body, head_only=head_only)

    # ------------------------------------------------------------------
    # Gallery settings (layout, theme)
    # ------------------------------------------------------------------

    def _serve_api_settings(self, head_only: bool = False) -> None:
        store = self.__class__.store
        layout = store.get("gallery_layout") or "grid"
        theme = store.get("theme") or "dark"
        body = _json.dumps({"layout": layout, "theme": theme}).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_settings_put(self) -> None:
        store = self.__class__.store
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b"{}"
        try:
            data = _json.loads(body)
        except Exception:
            self._send(400, "application/json", b'{"error":"bad json"}')
            return
        if "layout" in data:
            store.set("gallery_layout", data["layout"])
        if "theme" in data:
            store.set("theme", data["theme"])
        self._send(200, "application/json", b'{"ok":true}')

    # ------------------------------------------------------------------
    # Dedupe endpoints (duplicate detection)
    # ------------------------------------------------------------------

    def _serve_api_dedupe_stats(self, head_only: bool = False) -> None:
        """Return duplicate detection statistics."""
        store = self.__class__.store
        stats = store.get_duplicate_stats()
        body = _json.dumps(stats, separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_dedupe_exact(self, head_only: bool = False) -> None:
        """Return exact duplicate groups (SHA-256 identical)."""
        store = self.__class__.store
        groups = store.find_exact_duplicates()
        result = {
            "groups": [
                {
                    "type": g["type"],
                    "sha256": g.get("sha256", ""),
                    "member_count": g["member_count"],
                    "total_size": g["total_size"],
                    "deletable": g["deletable"],
                    "members": [
                        {
                            "id": m["id"],
                            "uid": m["user_id"],
                            "f": m["filename"],
                            "tid": m.get("tweet_id", ""),
                            "t": "video" if m.get("media_type") in ("video", "animated_gif") else "image",
                            "screen": m.get("screen_name") or "",
                            "display": m.get("display_name") or m.get("screen_name") or "",
                            "date": m.get("downloaded_at") or "",
                            "size": m.get("size", 0),
                        }
                        for m in g["members"]
                    ],
                }
                for g in groups
            ],
            "total_groups": len(groups),
            "total_deletable": sum(g["deletable"] for g in groups),
            "total_reclaimable": sum(g["total_size"] for g in groups),
        }
        body = _json.dumps(result, separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_dedupe_near(self, head_only: bool = False) -> None:
        """Return near duplicate groups (dHash similar)."""
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            threshold = int(qs.get("threshold", ["5"])[0])
        except ValueError:
            threshold = 5

        store = self.__class__.store
        groups = store.find_near_duplicates(threshold=threshold)
        result = {
            "groups": [
                {
                    "type": g["type"],
                    "distance": g.get("distance", 0),
                    "member_count": g["member_count"],
                    "total_size": g["total_size"],
                    "deletable": g["deletable"],
                    "members": [
                        {
                            "id": m["id"],
                            "uid": m["user_id"],
                            "f": m["filename"],
                            "tid": m.get("tweet_id", ""),
                            "t": "video" if m.get("media_type") in ("video", "animated_gif") else "image",
                            "screen": m.get("screen_name") or "",
                            "display": m.get("display_name") or m.get("screen_name") or "",
                            "date": m.get("downloaded_at") or "",
                            "size": m.get("size", 0),
                        }
                        for m in g["members"]
                    ],
                }
                for g in groups
            ],
            "total_groups": len(groups),
            "total_deletable": sum(g["deletable"] for g in groups),
            "total_reclaimable": sum(g["total_size"] for g in groups),
        }
        body = _json.dumps(result, separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_dedupe_semantic(self, head_only: bool = False) -> None:
        """Return semantic duplicate groups (CLIP vector similarity)."""
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            threshold = float(qs.get("threshold", ["0.95"])[0])
        except ValueError:
            threshold = 0.95

        store = self.__class__.store
        groups = store.find_semantic_duplicates(threshold=threshold)
        result = {
            "groups": [
                {
                    "type": g["type"],
                    "score": g.get("score", 0.0),
                    "member_count": g["member_count"],
                    "total_size": g["total_size"],
                    "deletable": g["deletable"],
                    "members": [
                        {
                            "id": m["id"],
                            "uid": m["user_id"],
                            "f": m["filename"],
                            "tid": m.get("tweet_id", ""),
                            "t": "video" if m.get("media_type") in ("video", "animated_gif") else "image",
                            "screen": m.get("screen_name") or "",
                            "display": m.get("display_name") or m.get("screen_name") or "",
                            "date": m.get("downloaded_at") or "",
                            "size": m.get("size", 0),
                        }
                        for m in g["members"]
                    ],
                }
                for g in groups
            ],
            "total_groups": len(groups),
            "total_deletable": sum(g["deletable"] for g in groups),
            "total_reclaimable": sum(g["total_size"] for g in groups),
        }
        body = _json.dumps(result, separators=(",", ":")).encode("utf-8")
        self._send_json(body, head_only=head_only)

    def _serve_api_tweets(self, head_only: bool = False) -> None:
        """Return all distinct tweet IDs in the database with metadata."""
        import json as _json
        store = self.__class__.store

        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            offset = max(0, int(qs.get("offset", ["0"])[0]))
        except (ValueError, TypeError):
            offset = 0
        try:
            limit = int(qs.get("limit", ["0"])[0])
        except (ValueError, TypeError):
            limit = 0

        all_rows = store.list_tweet_ids()
        total = len(all_rows)
        if limit > 0:
            rows = all_rows[offset:offset + limit]
        else:
            rows = all_rows[offset:]

        body = _json.dumps(
            {
                "items": [
                    {
                        "tid": r["tweet_id"],
                        "uid": r["user_id"],
                        "has_text": bool(r.get("has_text")),
                    }
                    for r in rows
                ],
                "total": total,
                "offset": offset,
                "limit": limit if limit > 0 else len(rows),
            },
            separators=(",", ":"),
        ).encode("utf-8")
        self._send_json(body, head_only=head_only)


def _build_task_argv(cmd: str, db_path: str, args: dict) -> list[str]:
    """Build a subprocess argv list for the requested download command."""
    base = [_sys.executable, "-m", "xdl"]
    if cmd == "user":
        username = args.get("username", "").strip().lstrip("@")
        if not username:
            raise ValueError("用户名不能为空")
        argv = base + ["user", username, "--single", "--db", db_path]
        limit = str(args.get("limit", 0) or 0)
        if limit != "0":
            argv += ["--limit", limit]
        if args.get("full"):
            argv += ["--full"]
        if args.get("media_type") == "image":
            argv += ["--image-only"]
        elif args.get("media_type") == "video":
            argv += ["--video-only"]
        return argv
    if cmd == "tweet":
        raw = args.get("ids", "").strip()
        if not raw:
            raise ValueError("推文ID/URL不能为空")
        ids = [x.strip() for x in raw.splitlines() if x.strip()]
        if not ids:
            raise ValueError("推文ID/URL不能为空")
        argv = base + ["tweet"] + ids + ["--single", "--db", db_path]
        if args.get("media_type") == "image":
            argv += ["--image-only"]
        elif args.get("media_type") == "video":
            argv += ["--video-only"]
        return argv
    if cmd == "likes":
        argv = base + ["likes", "--single", "--db", db_path]
        if args.get("me"):
            argv += ["--me", args["me"].strip().lstrip("@")]
        limit = str(args.get("limit", 0) or 0)
        if limit != "0":
            argv += ["--limit", limit]
        if args.get("full"):
            argv += ["--full"]
        if args.get("media_type") == "image":
            argv += ["--image-only"]
        elif args.get("media_type") == "video":
            argv += ["--video-only"]
        return argv
    if cmd == "merge-db":
        src = args.get("src", "").strip()
        if not src:
            raise ValueError("源DB路径不能为空")
        return base + ["merge-db", "--from", src, "--to", db_path, "--yes"]
    if cmd == "import-folder":
        folder = args.get("folder", "").strip()
        if not folder:
            raise ValueError("文件夹路径不能为空")
        argv = base + ["import-folder", folder, "--db", db_path]
        user_mode = args.get("user_mode", "existing")
        if user_mode == "new":
            display_name = args.get("display_name", "").strip()
            screen_name = args.get("screen_name", "").strip()
            if not display_name and not screen_name:
                raise ValueError("新建用户时需要填写显示名或 @handle")
            argv += ["--new-user", "--display-name", display_name]
            if screen_name:
                argv += ["--screen-name", screen_name]
        else:
            user_id = args.get("user_id", "").strip()
            if not user_id:
                raise ValueError("请选择要导入的已有用户")
            argv += ["--user-id", user_id]
        return argv
    if cmd == "refresh-tweets":
        argv = base + ["refresh-tweets", db_path]
        if args.get("update_existing"):
            argv += ["--update-existing"]
        limit = str(args.get("limit", 0) or 0)
        if limit != "0":
            argv += ["--limit", limit]
        return argv
    raise ValueError(f"未知命令: {cmd!r}")


def _task_reader(proc: "_subprocess.Popen[bytes]", task: dict, lock: "_threading.Lock") -> None:
    """Background thread: read subprocess output line-by-line and broadcast to SSE subscribers."""
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip("\n\r")
        with lock:
            task["log"].append(line)
            for q in task["subs"]:
                q.put(("log", line))
    proc.wait()
    with lock:
        task["running"] = False
        task["exit_code"] = proc.returncode
        for q in task["subs"]:
            q.put(("done", proc.returncode))


def _make_sqlite_handler(store: "SQLiteStore") -> type:
    """Return a handler class with *store* and task state bound as class attributes."""
    task_state: dict = {
        "proc": None,
        "running": False,
        "exit_code": None,
        "log": [],
        "subs": [],
    }
    return type("_BoundSQLiteHandler", (_SQLiteHandler,), {
        "store": store,
        "_task": task_state,
        "_task_lock": _threading.Lock(),
    })


# ---------------------------------------------------------------------------
# Quiet server — suppresses client-disconnect tracebacks
# ---------------------------------------------------------------------------

class _QuietServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that silently ignores client-disconnect errors.

    Browsers routinely abort in-flight requests (fast scrolling, navigation,
    prefetch cancellation). These produce ConnectionAbortedError /
    ConnectionResetError / BrokenPipeError that are harmless but noisy.
    """

    def handle_error(self, request, client_address) -> None:  # type: ignore[override]
        import sys
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def serve(path: str, port: int = 0) -> None:
    """Start the gallery HTTP server.

    *path*  - a ``.db`` or ``.xgal`` file.
    *port*  - 0 = let OS pick a free port (default).
    """
    target = Path(path).expanduser().resolve()

    if target.suffix == ".xgal":
        from .format.xgal_reader import XgalStore
        store = XgalStore(target)
        handler_cls = _make_sqlite_handler(store)
        label = f"XGAL: {target.name}"
    elif target.suffix == ".db":
        from .store import SQLiteStore
        store = SQLiteStore(target)
        handler_cls = _make_sqlite_handler(store)
        label = f"SQLite: {target.name}"
    else:
        console.print(f"[red]路径必须是 .db 或 .xgal 文件：{target}[/red]")
        console.print("[dim]文件夹模式已不再支持。使用 xdl export 将 DB 转换为文件夹。[/dim]")
        return

    server = _QuietServer(("127.0.0.1", port), handler_cls)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"

    console.print(f"[green]✓ Gallery server running[/green] ({label})")
    console.print(f"  [cyan]{url}[/cyan]  — press Ctrl+C to stop\n")

    # Open browser in background after a short delay
    Thread(target=lambda: (
        __import__("time").sleep(0.4),
        webbrowser.open(url),
    ), daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        console.print("\n[dim]Server stopped.[/dim]")
    finally:
        server.server_close()

