"""'dedupe' 命令 — 检测并可选删除 SQLite DB 中的重复媒体。

流程：扫描（计算哈希） → 报告 → 审查分组 → 删除
"""
from __future__ import annotations

from pathlib import Path

import click
from rich.panel import Panel
from rich.table import Table

from .._helpers import _fmt_bytes, console


@click.command("dedupe")
@click.argument("db_path", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--scan-only", is_flag=True, default=False,
    help="只计算哈希，不搜索重复项。",
)
@click.option(
    "--exact", is_flag=True, default=False,
    help="只显示精确（SHA-256）重复。",
)
@click.option(
    "--near", is_flag=True, default=False,
    help="只显示感知（dHash）重复。",
)
@click.option(
    "--semantic", is_flag=True, default=False,
    help="只显示语义（CLIP）重复。",
)
@click.option(
    "--threshold", default=5, show_default=True, type=int,
    help="感知重复检测的汉明距离阈值。",
)
@click.option(
    "--semantic-threshold", default=0.95, show_default=True, type=float,
    help="语义重复检测的 CLIP 余弦相似度阈值。",
)
@click.option(
    "--delete", is_flag=True, default=False,
    help="交互模式：逐组审查并删除重复项。",
)
@click.option(
    "-y", "--yes", is_flag=True, default=False,
    help="非交互模式：自动删除所有重复项（保留最旧）。",
)
@click.option(
    "--dry-run", is_flag=True, default=False,
    help="显示将要删除的内容，但不真正删除。",
)
def cmd_dedupe(
    db_path: str,
    scan_only: bool,
    exact: bool,
    near: bool,
    semantic: bool,
    threshold: int,
    semantic_threshold: float,
    delete: bool,
    yes: bool,
    dry_run: bool,
) -> None:
    """检测并可选删除 SQLite 相册数据库中的重复媒体。

    支持三种重复类型：
    - **精确**：字节完全一致（SHA-256 匹配） — 100% 精确。
    - **感知**：视觉相似（dHash 汉明距离 ≤ 阈值）。
    - **语义**：CLIP 向量相似（≥ 语义阈值），可发现不同裁剪/水印/分辨率的内容重复。

    运行 ``xdl dedupe <db>`` 扫描并查看汇总报告。
    加 ``--delete`` 进入交互式逐组审查。
    """
    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    if db.suffix != ".db":
        console.print(f"[red]✗ {db} 不是 .db 文件。[/red]")
        raise SystemExit(1)

    store = SQLiteStore(db)

    # ── Phase 1: compute missing hashes ──
    missing = store.count_missing_hashes()
    total_missing = missing["sha256"] + missing["dhash"]
    if total_missing > 0:
        console.print(
            f"[cyan]需要计算哈希：[/cyan] "
            f"{missing['sha256']} 缺 SHA-256, {missing['dhash']} 缺 dHash"
        )
        with console.status("[cyan]计算哈希中…[/cyan]") as status:
            result = store.compute_hashes(progress=lambda msg: status.update(f"[cyan]{msg}[/cyan]"))
        console.print(f"[green]✓ 已计算 {result['computed']} 个哈希[/green]\n")
    else:
        console.print("[dim]所有媒体已有哈希，跳过计算。[/dim]\n")

    if scan_only:
        store.close_all()
        return

    # ── Phase 2: find duplicates ──
    show_exact = not (near or semantic) or exact
    show_near = not (exact or semantic) or near
    show_semantic = not (exact or near) or semantic

    exact_groups = []
    near_groups = []
    semantic_groups = []

    if show_exact:
        with console.status("[cyan]搜索精确重复…[/cyan]"):
            exact_groups = store.find_exact_duplicates()

    if show_near:
        with console.status(f"[cyan]搜索感知重复（阈值 {threshold}）…[/cyan]"):
            near_groups = store.find_near_duplicates(threshold=threshold)

    if show_semantic:
        with console.status(f"[cyan]搜索语义重复（阈值 {semantic_threshold}）…[/cyan]"):
            semantic_groups = store.find_semantic_duplicates(threshold=semantic_threshold)

    # ── Phase 3: report ──
    _print_report(
        db.name, store, exact_groups, near_groups, semantic_groups,
        threshold, semantic_threshold,
    )

    # ── Phase 4: review / delete ──
    if delete or yes:
        _review_and_delete(
            store, exact_groups, near_groups, semantic_groups,
            yes=yes, dry_run=dry_run,
        )
    else:
        _print_groups_detail(exact_groups, near_groups, semantic_groups)

    store.close_all()


def _print_report(
    db_name: str,
    store,
    exact_groups: list[dict],
    near_groups: list[dict],
    semantic_groups: list[dict],
    threshold: int,
    semantic_threshold: float,
) -> None:
    """Print the summary report panel."""
    stats = store.get_duplicate_stats(threshold=threshold)

    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_row("媒体总数", f"{stats['total_media']:,}")
    t.add_row("已计算 SHA-256", f"{stats['with_sha256']:,}")
    t.add_row("已计算 dHash", f"{stats['with_dhash']:,}")
    t.add_row("已计算 CLIP 向量", f"{stats['with_embedding']:,}")

    t.add_row("", "")

    exact_deletable = sum(g["deletable"] for g in exact_groups)
    exact_reclaimable = sum(g.get("total_size", 0) for g in exact_groups)
    t.add_row("── 精确重复 ──", "")
    t.add_row("重复组", f"{len(exact_groups)}")
    t.add_row("重复文件", f"{sum(g['member_count'] for g in exact_groups)} (可删 {exact_deletable})")
    t.add_row("可回收空间", f"[green]{_fmt_bytes(exact_reclaimable)}[/green]")

    t.add_row("", "")

    near_deletable = sum(g["deletable"] for g in near_groups)
    near_reclaimable = sum(g.get("total_size", 0) for g in near_groups)
    t.add_row("── 感知重复 ──", f"[dim](阈值 {threshold})[/dim]")
    t.add_row("重复组", f"{len(near_groups)}")
    t.add_row("重复文件", f"{sum(g['member_count'] for g in near_groups)} (可删 {near_deletable})")
    t.add_row("可回收空间", f"[green]{_fmt_bytes(near_reclaimable)}[/green]")

    t.add_row("", "")

    semantic_deletable = sum(g["deletable"] for g in semantic_groups)
    semantic_reclaimable = sum(g.get("total_size", 0) for g in semantic_groups)
    t.add_row("── 语义重复 ──", f"[dim](阈值 {semantic_threshold})[/dim]")
    t.add_row("重复组", f"{len(semantic_groups)}")
    t.add_row("重复文件", f"{sum(g['member_count'] for g in semantic_groups)} (可删 {semantic_deletable})")
    t.add_row("可回收空间", f"[green]{_fmt_bytes(semantic_reclaimable)}[/green]")

    total_deletable = exact_deletable + near_deletable + semantic_deletable
    total_reclaimable = exact_reclaimable + near_reclaimable + semantic_reclaimable

    console.print(Panel(
        t,
        title=f"[cyan]重复检测报告 — {db_name}[/cyan]",
        border_style="blue" if total_deletable > 0 else "dim",
    ))

    if total_deletable > 0:
        console.print(
            f"\n[bold]共可删除 {total_deletable} 项，回收 {_fmt_bytes(total_reclaimable)}[/bold]"
        )
        console.print(
            "[dim]加 --delete 进入交互式审查，加 --delete --yes 自动删除，加 --dry-run 预览。[/dim]"
        )
    else:
        console.print("\n[green]✓ 没有发现可删除的重复项。[/green]")


def _print_groups_detail(exact_groups: list[dict], near_groups: list[dict], semantic_groups: list[dict]) -> None:
    """Print each duplicate group's members in detail."""
    all_groups = []
    if exact_groups:
        all_groups.extend([(g, "exact") for g in exact_groups])
    if near_groups:
        all_groups.extend([(g, "near") for g in near_groups])
    if semantic_groups:
        all_groups.extend([(g, "semantic") for g in semantic_groups])

    if not all_groups:
        return

    console.print()
    for i, (group, gtype) in enumerate(all_groups, 1):
        members = group["members"]
        if gtype == "exact":
            label = "精确重复"
        elif gtype == "near":
            label = "感知重复"
        else:
            label = "语义重复"
        extra = ""
        if gtype == "near":
            extra = f"  汉明距离 {group.get('distance', '?')}"
        elif gtype == "semantic":
            extra = f"  相似度 {group.get('score', '?')}"
        reclaimable = group.get("total_size", 0)

        console.print(
            f"[cyan]── {label}组 {i}/{len(all_groups)}{extra} ──[/cyan]  "
            f"{len(members)} 张  可删 {group['deletable']}  "
            f"可回收 {_fmt_bytes(reclaimable)}"
        )

        for j, m in enumerate(members):
            mark = "[green]✓ KEEP[/green]" if j == 0 else "[red]✗ DEL[/red]"
            screen = m.get("screen_name") or m.get("user_id", "?")
            date = (m.get("downloaded_at") or "")[:10]
            size = _fmt_bytes(m.get("size", 0))
            tid = m.get("tweet_id", "")
            console.print(
                f"  {mark}  {m['filename']}  @{screen}  {date}  {size}"
            )
            if tid:
                console.print(f"         [dim]https://x.com/i/status/{tid}[/dim]")
            console.print(
                f"         [dim]缩略图: /thumb/{m['user_id']}/{m['filename']}[/dim]"
            )
        console.print()


def _review_and_delete(
    store,
    exact_groups: list[dict],
    near_groups: list[dict],
    semantic_groups: list[dict],
    *,
    yes: bool,
    dry_run: bool,
) -> None:
    """Interactive group-by-group review, or non-interactive batch delete."""
    all_groups = []
    if exact_groups:
        all_groups.extend([(g, "exact") for g in exact_groups])
    if near_groups:
        all_groups.extend([(g, "near") for g in near_groups])
    if semantic_groups:
        all_groups.extend([(g, "semantic") for g in semantic_groups])

    if not all_groups:
        console.print("[dim]没有重复组需要处理。[/dim]")
        return

    to_delete: list[tuple[str, str]] = []  # (user_id, filename)

    if yes or dry_run:
        # Non-interactive: delete all marked items (keep oldest)
        for group, _ in all_groups:
            members = group["members"]
            for j, m in enumerate(members):
                if j > 0:  # skip the keep (first/oldest)
                    to_delete.append((m["user_id"], m["filename"]))

        if dry_run:
            console.print(f"\n[yellow]预览模式：将删除 {len(to_delete)} 项（不实际执行）[/yellow]")
            for uid, fn in to_delete:
                console.print(f"  [red]✗[/red]  {fn}  ({uid})")
            console.print("\n[dim]去掉 --dry-run 执行实际删除。[/dim]")
            return

        # Actual delete
        deleted = 0
        for uid, fn in to_delete:
            if store.delete_media(uid, fn):
                deleted += 1
        console.print(f"\n[green]✓ 已删除 {deleted} 个重复文件[/green]")
        return

    # Interactive: group by group
    console.print("\n[cyan]交互式审查模式[/cyan]  [dim](d=删除标记项 s=跳过 k=保留全部 a=全部删除后续)[/dim]\n")

    auto_delete_rest = False
    for i, (group, gtype) in enumerate(all_groups, 1):
        members = group["members"]
        if gtype == "exact":
            label = "精确"
        elif gtype == "near":
            label = "感知"
        else:
            label = "语义"
        extra = ""
        if gtype == "near":
            extra = f" 距离={group.get('distance', '?')}"
        elif gtype == "semantic":
            extra = f" 相似度={group.get('score', '?')}"
        console.print(f"[cyan]── {label}重复组 {i}/{len(all_groups)}{extra} ──[/cyan]")

        for j, m in enumerate(members):
            mark = "[green]✓[/green]" if j == 0 else "[red]✗[/red]"
            screen = m.get("screen_name") or m.get("user_id", "?")
            date = (m.get("downloaded_at") or "")[:10]
            size = _fmt_bytes(m.get("size", 0))
            console.print(f"  {mark}  {m['filename']}  @{screen}  {date}  {size}")

        if auto_delete_rest:
            for j, m in enumerate(members):
                if j > 0:
                    to_delete.append((m["user_id"], m["filename"]))
            console.print("  [dim]自动删除标记项[/dim]\n")
            continue

        choice = click.prompt(
            "  操作",
            type=click.Choice(["d", "s", "k", "a"], case_sensitive=False),
            default="d",
            show_choices=True,
        ).lower()

        if choice == "d":
            for j, m in enumerate(members):
                if j > 0:
                    to_delete.append((m["user_id"], m["filename"]))
            console.print(f"  [green]标记删除 {group['deletable']} 项[/green]\n")
        elif choice == "a":
            for j, m in enumerate(members):
                if j > 0:
                    to_delete.append((m["user_id"], m["filename"]))
            auto_delete_rest = True
            console.print("  [green]标记删除，后续全部自动删除[/green]\n")
        else:
            console.print("  [dim]跳过此组[/dim]\n")

    if not to_delete:
        console.print("[dim]没有选择任何要删除的项。[/dim]")
        return

    # Confirm and execute
    console.print(f"\n[yellow]即将删除 {len(to_delete)} 个文件。[/yellow]")
    if not click.confirm("确认删除？", default=True):
        console.print("[dim]已取消。[/dim]")
        return

    deleted = 0
    for uid, fn in to_delete:
        if store.delete_media(uid, fn):
            deleted += 1
    console.print(f"[green]✓ 已删除 {deleted} 个重复文件[/green]")
