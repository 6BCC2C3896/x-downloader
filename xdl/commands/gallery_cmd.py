"""'gallery' command — legacy stub (folder mode removed)."""
from __future__ import annotations

from typing import Optional

import click

from .._helpers import console


@click.command("gallery")
@click.option("--output", default=None, help="(deprecated — folder mode removed)")
def cmd_gallery(output: Optional[str]) -> None:
    """(Deprecated) Folder-mode gallery generation has been removed.

    Use ``xdl serve <db>`` to browse a SQLite gallery database in the browser.
    """
    console.print(
        "[yellow]The 'gallery' command is deprecated — folder mode has been removed.[/yellow]\n"
        "Use [bold]xdl serve <db>[/bold] to browse your media gallery instead."
    )
