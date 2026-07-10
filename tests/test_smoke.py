"""Smoke tests to verify the package imports without optional AI extras."""
from __future__ import annotations

import pytest

import xdl
from xdl import cli


def test_version():
    assert xdl.__version__ == "0.3.0"


def test_cli_commands_loaded():
    assert "user" in cli.cli.commands
    assert "likes" in cli.cli.commands
    assert "tweet" in cli.cli.commands
    assert "serve" in cli.cli.commands


def test_clip_encoder_imports_without_ai_extras():
    """The clip_encoder module should be importable without sentence-transformers/numpy."""
    from xdl import clip_encoder

    assert clip_encoder.MODEL_NAME == "OFA-Sys/chinese-clip-vit-base-patch16"


def test_clip_encoder_raises_helpful_error_on_usage():
    """Calling CLIP functions without AI extras should raise a clear ImportError."""
    from xdl import clip_encoder

    if clip_encoder.np is not None:
        pytest.skip("numpy is available; AI extras may be installed")

    with pytest.raises(ImportError) as exc_info:
        clip_encoder.encode_text("hello")
    assert "Install the AI extras" in str(exc_info.value)
