# AGENTS.md

## Project

`xdl` — CLI tool for downloading X/Twitter images, GIFs, and videos using browser cookie authentication. No developer account or API key needed. Built with Python 3.10+ / asyncio / httpx / click / rich.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -e .
```

Optional AI extras (CLIP semantic search + sqlite-vec vector index):

```bash
pip install -e ".[ai]"
```

Development dependencies (pytest, ruff):

```bash
pip install -e ".[dev]"
```

No lockfile — use `requirements.txt` or `pyproject.toml` deps directly.

## Run

```bash
xdl <command>          # after pip install -e .
python -m xdl <command> # alternative entrypoint
```

CLI entry point: `xdl/cli.py` → `main()` → click group. Each subcommand lives in `xdl/commands/<name>.py`.

## Development commands

Run lint and tests before committing:

```bash
ruff check .                # lint
pytest -v                   # run test suite
```

CI runs both of the above on Python 3.10, 3.11, and 3.12 via GitHub Actions.

For manual smoke testing (requires valid credentials):

```bash
xdl doctor                  # check credentials + API connectivity
xdl user <username> --limit 5  # smoke-test a download
python -c "from xdl import __version__; print(__version__)"  # import check
```

## Architecture

### Storage modes

- **folder** (default): files written to `downloads/<user>/`, tracked in `downloads/.x-dl-history.db` via `DownloadDB`
- **sqlite**: all media stored as BLOBs in a single `.db` file via `SQLiteStore`

Both satisfy the `KVStore` protocol (`xdl/db.py:16`) for cursor/resume state. Commands accept either via the `--mode` flag.

### Key modules

| Module | Role |
|---|---|
| `xdl/cli.py` | Click CLI entry, registers all subcommands |
| `xdl/client.py` | Async GraphQL client for X internal API (pagination, retries, rate-limiting) |
| `xdl/auth.py` | Cookie-based auth headers |
| `xdl/config.py` | Config loading: env vars → `.env` → `~/.x-downloader/config.json` |
| `xdl/commands/_feed.py` | Shared scan-and-download driver for `user` and `likes` commands (~90% shared logic) |
| `xdl/downloader.py` | Async concurrent download engine with exponential backoff |
| `xdl/store.py` | SQLite media BLOB store, embeddings, and deduplication |
| `xdl/db.py` | Folder-mode download history DB + `KVStore` protocol |
| `xdl/media_parser.py` | Tweet → `MediaItem` extraction |
| `xdl/clip_encoder.py` | CLIP text/image embedding for semantic search (requires `[ai]` extras) |
| `xdl/phash.py` | SHA-256 + dHash perceptual hashing for duplicate detection |
| `xdl/gallery.py` | Static HTML gallery generator (reads from `xdl/static/`) |
| `xdl/serve.py` | HTTP gallery server + REST API (stdlib `http.server`, no deps) |
| `xdl/thumb.py` | Video thumbnails via ffmpeg pipe (no temp files), image resize via Pillow |
| `xdl/archive.py` | X data archive (`like.js`) parser |
| `xdl/_fetch_ids.py` | Extract GraphQL query IDs from X's JS bundles |

### Additional commands

| Command | Module | Role |
|---|---|---|
| `xdl merge-db` | `xdl/commands/merge_db.py` | Merge one SQLite gallery DB into another |
| `xdl import-folder` | `xdl/commands/import_folder.py` | Import a local folder into a SQLite gallery |
| `xdl compute-embeddings` | `xdl/commands/compute_embeddings.py` | Compute CLIP embeddings for images in a DB |
| `xdl dedupe` | `xdl/commands/dedupe.py` | Find and remove exact/near-duplicate media |
| `xdl export` | `xdl/commands/export.py` | Export media from a SQLite DB to a folder tree |
| `xdl vacuum` | `xdl/commands/vacuum.py` | Compact and optimize a SQLite DB |

### GraphQL query IDs

Hardcoded defaults in `xdl/config.py:27-34`. X rotates these when it updates its frontend — stale IDs cause 400/404. Fix with `xdl update-ids` (fetches from X's JS bundles) or manually via `xdl config --query-id`.

### Config priority

Environment variables (`X_AUTH_TOKEN`, `X_CT0`, `X_PROXY`, `X_CONCURRENCY`, `X_OUTPUT_DIR`) override `.env` file which overrides `~/.x-downloader/config.json`.

## Conventions

- **Async throughout**: all network I/O uses `asyncio` + `httpx.AsyncClient`. CPU-bound work (`ffmpeg`, Pillow) runs in `asyncio.to_thread()`.
- **Windows UTF-8**: `cli.py` and `__main__.py` set console codepage to 65001 for Rich Unicode output.
- **No type checker in CI**: the codebase uses `from __future__ import annotations` and type hints but has no mypy/pyright config.
- **Static assets**: gallery CSS/JS/HTML live in `xdl/static/` (bundled via `package-data`). Edit those files, not the Python string templates.
- **Subcommands**: one file per command in `xdl/commands/`. Add new commands by creating the file and registering in `cli.py` with `cli.add_command()`.
- **`_feed.py` pattern**: `user` and `likes` commands share logic via `run_feed()` + `FeedSpec` dataclass. New feed-like commands should follow this pattern rather than duplicating scan logic.
