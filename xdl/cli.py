"""X Image Downloader — CLI entry point."""
from __future__ import annotations

import sys

# Windows: switch console to UTF-8 so Rich can display Unicode (✓, ⠋, etc.)
if sys.platform == "win32":
    import ctypes
    ctypes.windll.kernel32.SetConsoleOutputCP(65001)
    ctypes.windll.kernel32.SetConsoleCP(65001)

import click

from .commands.archive import cmd_import_archive
from .commands.compute_embeddings import cmd_compute_embeddings
from .commands.config import cmd_config
from .commands.dedupe import cmd_dedupe
from .commands.doctor import cmd_doctor
from .commands.export import cmd_export
from .commands.export_gallery import cmd_export_gallery
from .commands.gallery_cmd import cmd_gallery
from .commands.import_folder import cmd_import_folder
from .commands.init_db import cmd_init_db
from .commands.likes import cmd_likes
from .commands.merge_db import cmd_merge_db
from .commands.refresh_tweets import cmd_refresh_tweets
from .commands.serve_cmd import cmd_serve
from .commands.stats import cmd_rebuild_stats, cmd_stats
from .commands.thumbs import cmd_thumbs
from .commands.tweet import cmd_tweet
from .commands.update_ids import cmd_update_ids
from .commands.user import cmd_user
from .commands.vacuum import cmd_vacuum


@click.group()
def cli() -> None:
    """X (Twitter) 图片 / GIF / 视频下载器 — 使用浏览器 Cookie 鉴权。"""


cli.add_command(cmd_config)
cli.add_command(cmd_user)
cli.add_command(cmd_likes)
cli.add_command(cmd_tweet)
cli.add_command(cmd_doctor)
cli.add_command(cmd_gallery)
cli.add_command(cmd_serve)
cli.add_command(cmd_stats)
cli.add_command(cmd_rebuild_stats)
cli.add_command(cmd_thumbs)
cli.add_command(cmd_import_archive)
cli.add_command(cmd_merge_db)
cli.add_command(cmd_update_ids)
cli.add_command(cmd_compute_embeddings)
cli.add_command(cmd_export)
cli.add_command(cmd_export_gallery)
cli.add_command(cmd_vacuum)
cli.add_command(cmd_dedupe)
cli.add_command(cmd_import_folder)
cli.add_command(cmd_init_db)
cli.add_command(cmd_refresh_tweets)


def main() -> None:
    """Installed CLI entry point."""
    cli()


if __name__ == "__main__":
    cli()
