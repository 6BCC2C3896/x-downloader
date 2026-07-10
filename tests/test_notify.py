"""Tests for xdl.notify cross-platform desktop notifications."""
from __future__ import annotations

from unittest import mock

from xdl.notify import (
    is_enabled,
    notify,
    notify_cookie_expired,
    notify_download_complete,
)


def test_is_enabled_defaults_true():
    assert is_enabled({}) is True
    assert is_enabled({"notify": True}) is True
    assert is_enabled({"notify": False}) is False


@mock.patch("xdl.notify.subprocess.run")
def test_notify_windows_uses_powershell(mock_run):
    mock_run.return_value = mock.Mock(returncode=0)
    with mock.patch("sys.platform", "win32"):
        notify("title", "message")
    assert mock_run.called
    args = mock_run.call_args
    assert args[0][0][0] == "powershell"


@mock.patch("xdl.notify.subprocess.run")
def test_notify_macos_uses_osascript(mock_run):
    mock_run.return_value = mock.Mock(returncode=0)
    with mock.patch("sys.platform", "darwin"):
        notify("title", "message")
    assert mock_run.called
    args = mock_run.call_args
    assert args[0][0][0] == "osascript"


@mock.patch("xdl.notify.shutil.which")
@mock.patch("xdl.notify.subprocess.run")
def test_notify_linux_uses_notify_send(mock_run, mock_which):
    mock_which.return_value = "/usr/bin/notify-send"
    mock_run.return_value = mock.Mock(returncode=0)
    with mock.patch("sys.platform", "linux"):
        notify("title", "message")
    assert mock_run.called
    args = mock_run.call_args
    assert args[0][0] == ["notify-send", "title", "message"]


@mock.patch("xdl.notify.notify")
def test_notify_download_complete(mock_notify):
    notify_download_complete(10, 2, user="testuser")
    assert mock_notify.called
    title, message = mock_notify.call_args[0]
    assert title == "xdl 下载完成 — @testuser"
    assert "10" in message
    assert "2" in message


@mock.patch("xdl.notify.notify")
def test_notify_cookie_expired(mock_notify):
    notify_cookie_expired()
    assert mock_notify.called
    title, message = mock_notify.call_args[0]
    assert "Cookie" in title
    assert "auth_token" in message


@mock.patch("xdl.notify.subprocess.run")
def test_notify_silently_ignores_errors(mock_run):
    mock_run.side_effect = OSError("no notifier")
    # Should not raise
    notify("title", "message")
