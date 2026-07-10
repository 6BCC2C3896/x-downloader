"""'vacuum' 命令 — 回收空闲空间并优化 SQLite 相册数据库。

流程：扫描（估算可回收空间） → 报告 → 决定 → 执行
每个阶段通过 Rich 显示实时的分步状态消息。
"""
from __future__ import annotations

from pathlib import Path

import click
from rich.panel import Panel
from rich.status import Status
from rich.table import Table

from .._helpers import _fmt_bytes, console

# VACUUM reads + writes the entire database file.  Rough throughput:
#   SSD: ~200 MB/s read + ~150 MB/s write → ~70 MB/s effective → ~15 s/GB
#   HDD: ~120 MB/s read + ~80 MB/s write → ~50 MB/s effective → ~20 s/GB
# We use a conservative ~20 s/GB estimate so users aren't surprised.
_VACUUM_SEC_PER_GB = 20.0

# Below this fragmentation threshold, VACUUM's cost (full file rebuild) almost
# always exceeds its benefit (tiny reclaim).  We warn and require --force.
_LOW_FRAG_THRESHOLD = 1.0  # %


@click.command("vacuum")
@click.argument("db_path", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--analyze-only", is_flag=True, default=False,
    help="只运行 ANALYZE（更新查询计划器统计），跳过 VACUUM。",
)
@click.option(
    "-y", "--yes", is_flag=True, default=False,
    help="跳过确认提示并立即执行 VACUUM。",
)
@click.option(
    "--force", is_flag=True, default=False,
    help="即使碎片率很低也强制执行 VACUUM（不推荐）。",
)
def cmd_vacuum(db_path: str, analyze_only: bool, yes: bool, force: bool) -> None:
    """回收 SQLite .db 文件的空闲空间并优化。

    先扫描数据库估算可回收空间，展示报告，然后在运行 VACUUM 前确认。

    VACUUM 会重建整个数据库文件（读写完整文件），
    所以即使在可回收空间很少的大数据库上也可能耗时数分钟。
    碎片率较低时，建议使用更快的 WAL checkpoint。

    适合在大量删除或合并后使用。数据库必须未被占用
    （先停止 ``xdl serve``）。
    """
    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    if db.suffix != ".db":
        console.print(f"[red]✗ {db} 不是 .db 文件。[/red]")
        raise SystemExit(1)

    store = SQLiteStore(db)

    # ── --analyze-only: skip the scan/confirm flow, just run ANALYZE ──
    if analyze_only:
        console.print(f"[cyan]Running ANALYZE on {db.name}…[/cyan]")
        with store._conn() as conn:
            conn.execute("ANALYZE")
        console.print(f"[green]✓ ANALYZE complete.[/green]")
        store.close_all()
        return

    # ── Phase 1: scan — estimate reclaimable space with step-by-step status ──
    est = _run_with_status(
        f"扫描 {db.name}",
        lambda status: store.estimate_reclaimable(progress=status.update),
    )

    free_bytes = est["free_bytes"]
    frag_pct = est["fragmentation_pct"]
    db_gb = est["db_size"] / (1024 ** 3)
    est_vacuum_secs = max(1, int(db_gb * _VACUUM_SEC_PER_GB))
    est_vacuum_str = _fmt_duration(est_vacuum_secs)

    # ── Phase 2: report ──
    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_row("数据库大小", f"[bold]{_fmt_bytes(est['db_size'])}[/bold]")
    if est["wal_size"] > 0:
        t.add_row("WAL 文件", f"[dim]{_fmt_bytes(est['wal_size'])}[/dim]")
    t.add_row("总占用", f"[bold]{_fmt_bytes(est['total_size'])}[/bold]")
    t.add_row("表数量", f"{est['table_count']}")
    t.add_row("媒体记录", f"{est['media_count']:,}")
    t.add_row("页面大小", f"{est['page_size']:,} B")
    t.add_row("总页数", f"{est['page_count']:,}")
    t.add_row("空闲页数", f"{est['freelist_count']:,}")
    t.add_row("碎片率", f"{frag_pct}%")

    if free_bytes > 0:
        t.add_row("可回收空间", f"[green bold]{_fmt_bytes(free_bytes)}[/green bold]")
    t.add_row("预估 VACUUM 耗时", f"[yellow]{est_vacuum_str}[/yellow]")

    console.print(Panel(
        t,
        title=f"[cyan]扫描结果 — {db.name}[/cyan]",
        border_style="blue" if free_bytes > 0 else "dim",
    ))

    # ── Phase 3: decide ──
    # Case A: no free pages, no WAL → nothing to do at all
    if free_bytes == 0 and est["wal_size"] == 0:
        console.print(
            "[green]✓ 数据库已经很紧凑，没有空闲页可回收。[/green]\n"
            "[dim]如需更新查询统计，可加 --analyze-only。[/dim]"
        )
        store.close_all()
        return

    # Case B: low fragmentation — VACUUM is expensive but reclaims little.
    # Recommend a fast WAL checkpoint instead (or --force to override).
    if frag_pct < _LOW_FRAG_THRESHOLD and not force:
        console.print(
            f"\n[yellow]⚠ 碎片率仅 {frag_pct}%，VACUUM 预计耗时 {est_vacuum_str}[/yellow]"
            f"但仅可回收 [bold]{_fmt_bytes(free_bytes)}[/bold]。\n"
            f"[dim]VACUUM 会重建整个 {_fmt_bytes(est['db_size'])} 文件（读写各一份），"
            f"即使空闲页为 0 也要全量复制。[/dim]\n"
        )

        if est["wal_size"] > 0:
            console.print(
                f"[cyan]建议：使用快速 WAL 合并代替 VACUUM（< 1 秒）[/cyan]\n"
                f"[dim]只需合并 {_fmt_bytes(est['wal_size'])} WAL 日志，无需重建文件。[/dim]"
            )
            if yes or click.confirm("执行快速 WAL 合并？", default=True):
                _run_checkpoint(store, est)
                store.close_all()
                return
            console.print("[dim]已跳过。加 --force 可强制执行 VACUUM。[/dim]")
            store.close_all()
            return
        else:
            console.print(
                "[dim]没有 WAL 待合并。如仍需 VACUUM，加 --force 强制执行。[/dim]"
            )
            store.close_all()
            return

    # Case C: meaningful fragmentation — proceed with VACUUM
    hint_parts = []
    if free_bytes > 0:
        hint_parts.append(f"回收 {_fmt_bytes(free_bytes)} 空闲页空间")
    if est["wal_size"] > 0:
        hint_parts.append(f"合并 {_fmt_bytes(est['wal_size'])} WAL 日志")
    hint = " + ".join(hint_parts)

    console.print(
        f"\n[yellow]VACUUM 将重建数据库文件（{hint}）。[/yellow]\n"
        f"[dim]预计耗时 {est_vacuum_str}，期间数据库不可访问。[/dim]"
    )

    if not yes:
        click.confirm("确认执行 VACUUM？", abort=True)

    # ── Phase 4: execute — VACUUM with step-by-step status ──
    before = est["total_size"]
    console.print()

    result = _run_with_status(
        "执行 VACUUM",
        lambda status: store.vacuum(progress=status.update),
    )

    _print_result(result, est, before)
    store.close_all()


def _run_checkpoint(store, est: dict) -> None:
    """Run a fast WAL checkpoint and print the result."""
    before = est["total_size"]
    console.print()
    result = _run_with_status(
        "WAL 合并",
        lambda status: _checkpoint_with_status(store, status),
    )
    _print_result(result, est, before)


def _checkpoint_with_status(store, status):
    status.update("合并 WAL 日志…")
    return store.checkpoint_wal()


def _print_result(result: dict, est: dict, before: int) -> None:
    after = result["after"]
    reclaimed = result["reclaimed"]

    if reclaimed > 0:
        console.print(
            f"\n[green]✓ 完成！[/green] 回收了 [bold green]{_fmt_bytes(reclaimed)}[/bold green]\n"
            f"  {_fmt_bytes(before)} → [bold]{_fmt_bytes(after)}[/bold]"
        )
    elif est["wal_size"] > 0:
        console.print(
            f"\n[green]✓ 完成！[/green] WAL 日志已合并\n"
            f"  {_fmt_bytes(before)} → [bold]{_fmt_bytes(after)}[/bold]"
        )
    else:
        console.print(
            f"\n[green]✓ 完成。[/green] 数据库已经紧凑 "
            f"([bold]{_fmt_bytes(after)}[/bold]，无额外空间回收)"
        )


def _fmt_duration(seconds: int) -> str:
    if seconds < 60:
        return f"~{seconds} 秒"
    mins = seconds // 60
    secs = seconds % 60
    if mins < 60:
        return f"~{mins} 分 {secs} 秒" if secs else f"~{mins} 分钟"
    hours = mins // 60
    mins = mins % 60
    return f"~{hours} 时 {mins} 分"


def _run_with_status(title: str, fn):
    """Run *fn* with a Rich Status spinner whose text is updated by *fn*.

    *fn* receives the :class:`Status` object and can call ``status.update(msg)``
    to report progress at each sub-step.  Returns whatever *fn* returns.
    """
    with Status(f"[cyan]{title}…[/cyan]", console=console) as status:
        return fn(status)
