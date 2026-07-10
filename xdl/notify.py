"""Cross-platform desktop notifications for xdl.

Uses only the stdlib ``subprocess`` module. Falls back silently to console output
when no native notifier is available or the notification fails.
"""
from __future__ import annotations

import shutil
import subprocess
import sys


def _notify_windows(title: str, message: str) -> bool:
    """Try to show a Windows 10/11 toast notification via PowerShell.

    Falls back to a WScript.Shell popup if the Windows Runtime toast fails.
    """
    # Windows Runtime toast
    ps = r"""
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime] | Out-Null
        $title = $env:XDL_NOTIFY_TITLE
        $message = $env:XDL_NOTIFY_MESSAGE
        $template = '<toast><visual><binding template="ToastText02"><text id="1">{0}</text><text id="2">{1}</text></binding></visual></toast>'
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml([string]::Format($template, $title, $message))
        $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("xdl").Show($toast)
    } catch {
        $wsh = New-Object -ComObject WScript.Shell
        $wsh.Popup($message, 5, $title, 0) | Out-Null
    }
    """
    env = {
        "XDL_NOTIFY_TITLE": title,
        "XDL_NOTIFY_MESSAGE": message,
    }
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            env={**__import__("os").environ, **env},
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return True
    except Exception:
        return False


def _notify_macos(title: str, message: str) -> bool:
    """Show a macOS notification via osascript."""
    script = f'display notification {message!r} with title {title!r}'
    try:
        subprocess.run(
            ["osascript", "-e", script],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return True
    except Exception:
        return False


def _notify_linux(title: str, message: str) -> bool:
    """Show a Linux notification via notify-send."""
    if not shutil.which("notify-send"):
        return False
    try:
        subprocess.run(
            ["notify-send", title, message],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return True
    except Exception:
        return False


def notify(title: str, message: str) -> None:
    """Show a native desktop notification if possible.

    Notifications are silently skipped if the platform notifier is unavailable
    or the call fails. The function never raises.
    """
    try:
        if sys.platform == "win32":
            _notify_windows(title, message)
        elif sys.platform == "darwin":
            _notify_macos(title, message)
        else:
            _notify_linux(title, message)
    except Exception:
        pass


def notify_download_complete(downloaded: int, skipped: int, user: str = "") -> None:
    """Notify that a batch download has finished."""
    title = "xdl 下载完成"
    if user:
        title += f" — @{user}"
    message = f"已下载 {downloaded} 项"
    if skipped:
        message += f"，跳过 {skipped} 项"
    notify(title, message)


def notify_cookie_expired() -> None:
    """Notify that the stored X cookies have expired."""
    notify("xdl Cookie 已过期", "请重新运行 xdl config 更新 auth_token 和 ct0")


def is_enabled(config: dict) -> bool:
    """Return True if desktop notifications are enabled in config."""
    return config.get("notify", True)
