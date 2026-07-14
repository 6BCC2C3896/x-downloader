"""Smoke tests to verify the package imports without optional AI extras."""
from __future__ import annotations

import pytest

import xdl
from xdl import cli


def test_version():
    assert xdl.__version__ == "0.4.0"


def test_cli_commands_loaded():
    assert "user" in cli.cli.commands
    assert "likes" in cli.cli.commands
    assert "tweet" in cli.cli.commands
    assert "serve" in cli.cli.commands
    assert "init-db" in cli.cli.commands


def test_clip_encoder_imports_without_ai_extras():
    """The clip_encoder module should be importable without sentence-transformers/numpy."""
    from xdl import clip_encoder

    assert clip_encoder.MODEL_NAME == "OFA-Sys/chinese-clip-vit-base-patch16"


def test_init_db_creates_empty_db(tmp_path):
    """init-db should create an empty SQLite gallery DB with the correct schema."""
    from click.testing import CliRunner

    from xdl.cli import cli as xdl_cli

    db_path = tmp_path / "empty-gallery.db"
    result = CliRunner().invoke(xdl_cli, ["init-db", str(db_path)])

    assert result.exit_code == 0, result.output
    assert db_path.exists()

    import sqlite3

    with sqlite3.connect(db_path) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        assert "users" in tables
        assert "media" in tables
        assert "tweets" in tables

        version = conn.execute(
            "SELECT value FROM settings WHERE key='schema_version'"
        ).fetchone()
        assert version is not None


def test_clip_encoder_raises_helpful_error_on_usage():
    """Calling CLIP functions without AI extras should raise a clear ImportError."""
    from xdl import clip_encoder

    if clip_encoder.np is not None:
        pytest.skip("numpy is available; AI extras may be installed")

    with pytest.raises(ImportError) as exc_info:
        clip_encoder.encode_text("hello")
    assert "Install the AI extras" in str(exc_info.value)
