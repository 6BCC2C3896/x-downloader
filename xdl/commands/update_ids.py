"""'update-ids' 命令 — 获取最新的 GraphQL Query ID 并保存。"""
from __future__ import annotations

import asyncio
from typing import Optional

import click
from rich.table import Table

from .._fetch_ids import TARGETS, fetch_ids
from .._helpers import console
from ..config import get_config_path, load_config, save_config


@click.command("update-ids")
@click.option(
    "--proxy", default=None,
    help='代理 URL（默认使用配置中的代理），'
         '例如 "http://127.0.0.1:7890" 或 "socks5://127.0.0.1:1080"',
)
@click.option(
    "--dry-run", is_flag=True, default=False,
    help="显示获取到的 ID，但不写入配置",
)
@click.option(
    "--yes", "-y", "assume_yes", is_flag=True, default=False,
    help="跳过确认提示并立即保存",
)
@click.option(
    "--debug", is_flag=True, default=False,
    help="打印 JS 包扫描进度",
)
def cmd_update_ids(
    proxy: Optional[str],
    dry_run: bool,
    assume_yes: bool,
    debug: bool,
) -> None:
    """从 X Web 客户端自动获取当前 GraphQL Query ID 并更新配置。

    X 会定期轮换这些 ID；当下载失败时，此命令可一步刷新它们
    （替代手动的 _fetch_ids.py 流程）。
    """
    cfg = load_config()
    effective_proxy = proxy if proxy is not None else (cfg.get("proxy") or None)
    current: dict[str, str] = dict(cfg.get("query_ids", {}))

    console.print(f"[dim]使用代理: {effective_proxy or '（无）'}[/dim]")

    _on_progress = (lambda m: console.print(f"[dim]{m}[/dim]")) if debug else None

    try:
        with console.status("[bold]正在从 x.com 获取最新 Query ID…[/bold]"):
            found = asyncio.run(fetch_ids(effective_proxy, _on_progress))
    except Exception as exc:  # network/proxy/TLS failures
        console.print(f"[bold red]获取 Query ID 失败:[/bold red] {exc}")
        raise SystemExit(1)

    if not found:
        console.print(
            "[bold red]未找到 Query ID。[/bold red] "
            "X 可能已更改 JS 包结构。\n"
            "可尝试从浏览器 DevTools → Network 手动复制 ID，然后运行:\n"
            '  [dim]xdl config --query-id "UserTweets=<ID>"[/dim]'
        )
        raise SystemExit(1)

    # Build a comparison table: name | current | fetched | status
    table = Table(title="GraphQL Query IDs", show_lines=False)
    table.add_column("名称", style="cyan", no_wrap=True)
    table.add_column("当前")
    table.add_column("获取到")
    table.add_column("状态", no_wrap=True)

    changed: dict[str, str] = {}
    missing: list[str] = []
    for name in TARGETS:
        old = current.get(name, "")
        new = found.get(name, "")
        if not new:
            missing.append(name)
            table.add_row(name, old or "[dim](未设置)[/dim]", "[dim]—[/dim]", "[yellow]未找到[/yellow]")
        elif new == old:
            table.add_row(name, old, new, "[dim]未变化[/dim]")
        else:
            changed[name] = new
            table.add_row(
                name, old or "[dim](未设置)[/dim]", new, "[green]已更新[/green]"
            )

    console.print(table)

    if missing:
        console.print(
            f"[yellow]⚠ 未能定位 {len(missing)} 个 ID: "
            f"{', '.join(missing)}。保留现有值。[/yellow]"
        )

    if not changed:
        console.print("[green]✓ 所有 Query ID 已为最新。[/green]")
        return

    if dry_run:
        console.print(
            f"[dim]模拟运行 — 将会更新 {len(changed)} 个 ID。"
            "去掉 --dry-run 后保存。[/dim]"
        )
        return

    if not assume_yes and not click.confirm(
        f"更新配置中的 {len(changed)} 个 Query ID？", default=True
    ):
        console.print("[yellow]已中止。未写入任何更改。[/yellow]")
        return

    current.update(changed)
    cfg["query_ids"] = current
    save_config(cfg)
    console.print(
        f"[green]✓ 已更新 {len(changed)} 个 Query ID。[/green]\n"
        f"配置路径: [dim]{get_config_path()}[/dim]"
    )
