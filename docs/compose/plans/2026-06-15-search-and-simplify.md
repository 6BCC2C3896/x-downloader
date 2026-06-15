# 搜索功能 & 简化存储 实施计划

> **对于代理执行者：** 必须使用子技能 compose:subagent（推荐）或 compose:execute 逐任务执行此计划。步骤使用 checkbox（`- [ ]`）语法进行跟踪。

**目标：** 在 serve 画廊中添加统一的 CLIP 向量搜索（文本搜图 + 以图搜图），移除文件夹存储模式，并添加 DB 导出为文件夹的命令。

**架构：**
- 从 CLI 命令和 serve 中移除文件夹模式，仅保留 SQLite DB 模式。
- 搜索使用中文 CLIP 模型（`OFA-Sys/chinese-clip-vit-base-patch16`）将文本和图片编码为向量，存储在**同一个 .db 文件**的 `image_embeddings` 表中，通过余弦相似度检索。
- 文本查询和图片查询走同一套向量检索流程。
- 新增 `xdl export` 命令，将 DB 内容导出为文件夹结构。
- 新增 `xdl compute-embeddings` 命令，为已有 DB 文件批量计算向量。
- 前端在媒体网格视图中添加搜索栏，支持文本输入和图片上传。

**中文 CLIP 模型选择：** `OFA-Sys/chinese-clip-vit-base-patch16`
- 原生中文训练，文本搜图效果最佳
- 首次使用自动从 HuggingFace 下载（约 400MB），之后缓存在 `~/.cache/huggingface/`
- 替代方案：`clip-ViT-B-32-multilingual`（多语言 CLIP），中文效果略差但文件更小

**向量存储位置：** 同一个 `.db` 文件中的 `image_embeddings` 表，不需要额外文件。

**技术栈：** Python 3.10+, SQLite, Pillow, sentence-transformers（CLIP）, Click, 原生 JS SPA

---

## 文件结构

| 文件 | 变更 | 用途 |
|------|------|------|
| `xdl/store.py` | 修改 | 添加 `image_embeddings` 表、向量存储与检索方法 |
| `xdl/clip_encoder.py` | 新建 | 中文 CLIP 模型封装：文本编码、图片编码、余弦相似度 |
| `xdl/commands/user.py` | 修改 | 移除 `--folder` 标志，保留 `--db` 必填 |
| `xdl/commands/likes.py` | 修改 | 移除 `--folder` 标志，保留 `--db` 必填 |
| `xdl/commands/tweet.py` | 修改 | 移除 `--folder` 标志，保留 `--db` 必填 |
| `xdl/commands/export.py` | 新建 | 新 `xdl export` 命令：DB → 文件夹 |
| `xdl/commands/compute_embeddings.py` | 新建 | 新 `xdl compute-embeddings` 命令：为已有 DB 计算向量 |
| `xdl/cli.py` | 修改 | 注册 `export` 和 `compute-embeddings` 命令 |
| `xdl/serve.py` | 修改 | 移除 `_FolderHandler`，添加搜索 API 端点 |
| `xdl/gallery.py` | 修改 | 移除文件夹模式 HTML 生成，简化为仅 API 模式 |
| `xdl/static/gallery.js` | 修改 | 添加搜索 UI、图片上传、搜索结果渲染 |
| `xdl/static/gallery.css` | 修改 | 添加搜索栏样式 |
| `xdl/static/gallery.html` | 修改 | 添加搜索栏 HTML |
| `pyproject.toml` | 修改 | 添加 `sentence-transformers` 依赖 |

---

## 任务 1：移除 CLI 命令中的 `--folder` 标志

**覆盖：** 简化存储 — 从下载命令中移除文件夹模式

**文件：**
- 修改：`xdl/commands/user.py`
- 修改：`xdl/commands/likes.py`
- 修改：`xdl/commands/tweet.py`
- 修改：`xdl/commands/_feed.py`

- [ ] **步骤 1：从 `user.py` 移除 `--folder`**

从 click 装饰器和函数签名中完全移除 `--folder` 选项。

在 `xdl/commands/user.py` 中：
```python
# 移除：
@click.option(
    "--folder", is_flag=True, default=False,
    help="Use folder storage instead of single SQLite .db file"
)

# 在 cmd_user 签名中移除 `folder: bool` 参数
# 将：storage_mode = "folder" if folder else None
# 改为：storage_mode = None
```

- [ ] **步骤 2：从 `likes.py` 移除 `--folder`**

同上模式 — 移除 `--folder` 选项和 `folder` 参数。

- [ ] **步骤 3：从 `tweet.py` 移除 `--folder`**

同上 — 移除 `--folder` 选项和 `folder` 参数。

- [ ] **步骤 4：从 `_feed.py` 移除 `storage_mode` 参数**

在 `run_feed()` 中，将：
```python
eff_mode = "sqlite" if single else (storage_mode or cfg.get("storage_mode", "folder"))
```
改为：
```python
eff_mode = "sqlite"  # 文件夹模式已移除
```

从 `run_feed()` 签名中完全移除 `storage_mode` 参数。

- [ ] **步骤 5：验证**

运行：`python -c "from xdl import __version__; print(__version__)"`
运行：`python -m xdl user --help` — 确认无 `--folder`，`--db` 必填。

---

## 任务 2：从 `serve.py` 移除文件夹模式

**覆盖：** 简化 serve — 仅支持 DB 模式

**文件：**
- 修改：`xdl/serve.py`

- [ ] **步骤 1：删除 `_FolderHandler` 类和 `_make_folder_handler()`**

- [ ] **步骤 2：简化 `serve()` 函数**

```python
def serve(path: str, port: int = 0) -> None:
    target = Path(path).expanduser().resolve()
    if target.suffix != ".db":
        console.print(f"[red]路径必须是 .db 文件：{target}[/red]")
        console.print("[dim]文件夹模式已不再支持。使用 xdl export 将 DB 转换为文件夹。[/dim]")
        return
    from .store import SQLiteStore
    store = SQLiteStore(target)
    handler_cls = _make_sqlite_handler(store)
    # ... 其余不变
```

- [ ] **步骤 3：验证**

运行：`python -c "from xdl.serve import serve; print('OK')"`

---

## 任务 3：简化 `gallery.py` — 移除文件夹模式

**覆盖：** 简化 gallery — 仅 API 模式

**文件：**
- 修改：`xdl/gallery.py`

- [ ] **步骤 1：简化 `build_gallery_html()` 为无参数 API-only 模式**

```python
def build_gallery_html() -> str:
    """构建并返回完整的画廊 HTML 字符串（仅 API 模式）。"""
    config_js = '\n'.join((
        "let USERS = [];",
        "const _API_MODE = true;",
        'const _MEDIA_BASE = "/media";',
        'const _THUMB_BASE = "/thumb";',
    ))
    _repl = {
        "__GALLERY_CSS__": _read_static("gallery.css"),
        "__CONFIG_JS__": config_js,
        "__GALLERY_JS__": _read_static("gallery.js"),
        "__META_TEXT__": "加载中…",
    }
    template = _read_static("gallery.html")
    return re.sub(
        "|".join(re.escape(k) for k in _repl),
        lambda m: _repl[m.group(0)],
        template,
    )
```

- [ ] **步骤 2：将 `generate_gallery()` 改为空操作**

```python
def generate_gallery(output_dir: Path) -> None:
    """空操作 — 文件夹模式已移除。"""
    pass
```

- [ ] **步骤 3：移除未使用的辅助函数**

移除 `_scan_output_dir()`、`_parse_folder_name()`、`_collect_media_files()`、`_media_thumb_html()`。

- [ ] **步骤 4：更新 `serve.py` 中的调用**

```python
def _serve_gallery(self, head_only: bool = False) -> None:
    from .gallery import build_gallery_html
    html = build_gallery_html()
    self._send(200, "text/html; charset=utf-8", html.encode("utf-8"), head_only=head_only)
```

- [ ] **步骤 5：验证**

运行：`python -c "from xdl.gallery import build_gallery_html; html = build_gallery_html(); print(len(html))"`

---

## 任务 4：创建 `xdl export` 命令（DB → 文件夹）

**覆盖：** 添加 DB 到文件夹的导出命令

**文件：**
- 新建：`xdl/commands/export.py`
- 修改：`xdl/cli.py`

- [ ] **步骤 1：创建 `xdl/commands/export.py`**

```python
"""'export' 命令 — 将 SQLite DB 导出为文件夹结构。"""
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console(legacy_windows=False)


@click.command("export")
@click.argument("db_path", type=click.Path(exists=True))
@click.option("--output", default=None, help="输出目录（默认：DB 文件所在目录）")
def cmd_export(db_path: str, output: str | None) -> None:
    """将 SQLite .db 文件导出为文件夹结构。"""
    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    out_dir = Path(output).expanduser().resolve() if output else db.parent / db.stem
    out_dir.mkdir(parents=True, exist_ok=True)

    store = SQLiteStore(db)
    users = store.list_users_with_previews(preview_limit=0)

    if not users:
        console.print("[yellow]数据库中未找到用户。[/yellow]")
        return

    total_files = 0
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), console=console) as progress:
        task = progress.add_task("导出中...", total=len(users))
        for u in users:
            uid = u["user_id"]
            screen = u["screen_name"] or uid
            display = u["display_name"] or screen
            folder_path = out_dir / f"{display}_{screen}_{uid}"
            folder_path.mkdir(parents=True, exist_ok=True)
            for row in store.list_media(uid):
                data = store.get_media_blob(uid, row["filename"])
                if data:
                    (folder_path / row["filename"]).write_bytes(data)
                    total_files += 1
            progress.update(task, advance=1, description=f"已导出 @{screen}")

    store.close_all()
    console.print(f"\n[green]✓ 已导出[/green] {total_files} 个文件来自 {len(users)} 位用户到 {out_dir}")
```

- [ ] **步骤 2：在 `cli.py` 中注册**

```python
from .commands.export import cmd_export
from .commands.compute_embeddings import cmd_compute_embeddings
cli.add_command(cmd_export)
cli.add_command(cmd_compute_embeddings)
```

- [ ] **步骤 3：验证**

运行：`python -m xdl export --help`

---

## 任务 5：创建 `xdl compute-embeddings` 命令（为已有 DB 计算向量）

**覆盖：** 已有 DB 的向量计算

**文件：**
- 新建：`xdl/commands/compute_embeddings.py`
- 修改：`xdl/cli.py`

- [ ] **步骤 1：创建 `xdl/commands/compute_embeddings.py`**

```python
"""'compute-embeddings' 命令 — 为已有 DB 中的图片计算 CLIP 向量。"""
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console(legacy_windows=False)


@click.command("compute-embeddings")
@click.argument("db_path", type=click.Path(exists=True))
def cmd_compute_embeddings(db_path: str) -> None:
    """为 SQLite DB 中所有图片计算 CLIP 向量，用于搜索功能。

    DB_PATH 是 xdl 创建的 .db 文件路径。

    向量直接存储在同一个 .db 文件的 image_embeddings 表中。
    首次运行会下载中文 CLIP 模型（约 400MB），之后缓存。
    """
    from ..store import SQLiteStore

    db = Path(db_path).expanduser().resolve()
    store = SQLiteStore(db)

    console.print(f"[cyan]正在加载中文 CLIP 模型…[/cyan]")
    # 预热模型（下载 + 加载）
    from ..clip_encoder import encode_text
    encode_text("预热")

    console.print(f"[cyan]正在计算向量…[/cyan]")
    count = store.compute_missing_embeddings()

    store.close_all()
    if count > 0:
        console.print(f"[green]✓ 已为 {count} 张图片计算向量[/green]")
    else:
        console.print("[yellow]所有图片已有向量，无需计算。[/yellow]")
```

- [ ] **步骤 2：在 `cli.py` 中注册**

```python
from .commands.compute_embeddings import cmd_compute_embeddings
cli.add_command(cmd_compute_embeddings)
```

- [ ] **步骤 3：验证**

运行：`python -m xdl compute-embeddings --help`
预期：显示 `DB_PATH` 参数的帮助信息。

---

## 任务 6：创建 CLIP 编码器模块

**覆盖：** 搜索基础设施 — 中文 CLIP 向量编码

**文件：**
- 新建：`xdl/clip_encoder.py`
- 修改：`pyproject.toml`

- [ ] **步骤 1：添加依赖**

在 `pyproject.toml` 的 `dependencies` 中添加：
```toml
"sentence-transformers>=2.2.0",
```

- [ ] **步骤 2：创建 `xdl/clip_encoder.py`**

```python
"""中文 CLIP 模型封装 — 文本和图片的向量编码。

使用 OFA-Sys/chinese-clip-vit-base-patch16 模型，原生中文训练，
首次使用自动从 HuggingFace 下载（约 400MB），缓存在 ~/.cache/huggingface/。
"""
from __future__ import annotations

import threading
from io import BytesIO
from typing import Optional

import numpy as np

_MODEL_NAME = "OFA-Sys/chinese-clip-vit-base-patch16"
_model = None
_model_lock = threading.Lock()


def _get_model():
    """懒加载中文 CLIP 模型（线程安全，单例）。"""
    global _model
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(_MODEL_NAME)
        return _model


def encode_text(text: str) -> bytes:
    """将中文/英文文本编码为 CLIP 向量，返回序列化的 float32 bytes。"""
    model = _get_model()
    vec = model.encode(text, normalize_embeddings=True)
    return vec.astype(np.float32).tobytes()


def encode_image(data: bytes) -> Optional[bytes]:
    """将图片 bytes 编码为 CLIP 向量，返回序列化的 float32 bytes。
    如果不是有效图片则返回 None。
    """
    try:
        from PIL import Image
        img = Image.open(BytesIO(data)).convert("RGB")
        model = _get_model()
        vec = model.encode(img, normalize_embeddings=True)
        return vec.astype(np.float32).tobytes()
    except Exception:
        return None


def cosine_similarity(a: bytes, b: bytes) -> float:
    """计算两个序列化向量的余弦相似度。"""
    va = np.frombuffer(a, dtype=np.float32)
    vb = np.frombuffer(b, dtype=np.float32)
    return float(np.dot(va, vb))
```

- [ ] **步骤 3：验证**

运行：`python -c "from xdl.clip_encoder import encode_text; v = encode_text('测试'); print(len(v))"`
预期：首次运行下载模型（约 400MB），之后输出 `1024`（向量维度）。

---

## 任务 7：为 `store.py` 添加向量存储与检索

**覆盖：** 搜索基础设施 — 向量存储

**文件：**
- 修改：`xdl/store.py`

- [ ] **步骤 1：在 `_setup()` 中添加 `image_embeddings` 表**

```sql
CREATE TABLE IF NOT EXISTS image_embeddings (
    user_id   TEXT NOT NULL,
    filename  TEXT NOT NULL,
    embedding BLOB NOT NULL,
    PRIMARY KEY (user_id, filename)
);
CREATE INDEX IF NOT EXISTS idx_emb_user ON image_embeddings(user_id);
```

- [ ] **步骤 2：添加保存和查询方法**

```python
def save_embedding(self, user_id: str, filename: str, embedding: bytes) -> None:
    """保存 CLIP 向量。"""
    with self._conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO image_embeddings (user_id, filename, embedding) VALUES (?, ?, ?)",
            (user_id, filename, embedding),
        )

def get_all_embeddings(self) -> list[dict]:
    """获取所有已存储的向量。返回 [{user_id, filename, embedding}]。"""
    with self._conn() as conn:
        rows = conn.execute(
            "SELECT user_id, filename, embedding FROM image_embeddings"
        ).fetchall()
    return [{"user_id": r["user_id"], "filename": r["filename"], "embedding": r["embedding"]} for r in rows]

def compute_missing_embeddings(self) -> int:
    """为所有没有向量的媒体（非视频）计算 CLIP 向量。返回新增数量。"""
    from .clip_encoder import encode_image
    count = 0
    with self._conn() as conn:
        rows = conn.execute("""
            SELECT m.user_id, m.filename, m.data
            FROM media m
            LEFT JOIN image_embeddings e ON m.user_id = e.user_id AND m.filename = e.filename
            WHERE e.user_id IS NULL AND m.media_type != 'video'
        """).fetchall()
        for row in rows:
            emb = encode_image(row["data"])
            if emb:
                conn.execute(
                    "INSERT OR REPLACE INTO image_embeddings (user_id, filename, embedding) VALUES (?, ?, ?)",
                    (row["user_id"], row["filename"], emb),
                )
                count += 1
    return count
```

- [ ] **步骤 3：验证**

运行：`python -c "from xdl.store import SQLiteStore; print('OK')"`

---

## 任务 8：为 `serve.py` 添加搜索 API 端点

**覆盖：** 统一搜索 API — 文本和图片都走向量检索

**文件：**
- 修改：`xdl/serve.py`

- [ ] **步骤 1：添加 `/api/search` 端点（统一搜索）**

在 `_handle()` 路由中添加：
```python
elif path == "/api/search":
    self._serve_api_search(head_only)
elif path == "/api/search-image":
    self._serve_api_search_image(head_only)
elif path == "/api/compute-embeddings":
    self._serve_api_compute_embeddings(head_only)
```

添加文本搜索处理方法：
```python
def _serve_api_search(self, head_only: bool = False) -> None:
    parsed = urllib.parse.urlparse(self.path)
    qs = urllib.parse.parse_qs(parsed.query)
    q = (qs.get("q", [""])[0] or "").strip()
    limit_s = qs.get("limit", ["100"])[0]
    try:
        limit = min(int(limit_s), 500)
    except ValueError:
        limit = 100

    if not q:
        self._send_json(b'{"items":[]}', head_only=head_only)
        return

    store = self.__class__.store
    from .clip_encoder import encode_text, cosine_similarity
    from .gallery import _snowflake_ms

    # 编码文本查询
    query_vec = encode_text(q)

    # 获取所有向量并计算相似度
    all_embs = store.get_all_embeddings()
    results = []
    for e in all_embs:
        sim = cosine_similarity(query_vec, e["embedding"])
        results.append({"user_id": e["user_id"], "filename": e["filename"], "score": sim})

    results.sort(key=lambda x: x["score"], reverse=True)
    results = results[:limit]

    # 补充元数据
    items = []
    with store._conn() as conn:
        for r in results:
            row = conn.execute(
                "SELECT media_type, tweet_id FROM media WHERE user_id=? AND filename=?",
                (r["user_id"], r["filename"]),
            ).fetchone()
            if not row:
                continue
            t_norm = "video" if row["media_type"] in ("video", "animated_gif") else "image"
            ts = _snowflake_ms(row["tweet_id"]) if row["tweet_id"] else 0
            item = {"f": r["filename"], "t": t_norm, "uid": r["user_id"], "score": round(r["score"], 4)}
            if ts: item["ts"] = ts
            if row["tweet_id"]: item["tid"] = row["tweet_id"]
            items.append(item)

    body = json.dumps({"items": items, "query": q}, separators=(",", ":")).encode("utf-8")
    self._send_json(body, head_only=head_only, etag=_etag_json(body))
```

添加图片搜索处理方法：
```python
def _serve_api_search_image(self, head_only: bool = False) -> None:
    parsed = urllib.parse.urlparse(self.path)
    qs = urllib.parse.parse_qs(parsed.query)
    limit_s = qs.get("limit", ["100"])[0]
    try:
        limit = min(int(limit_s), 500)
    except ValueError:
        limit = 100

    length = int(self.headers.get("Content-Length", 0))
    if length == 0:
        self._send(400, "application/json", b'{"error":"no image data"}')
        return

    raw = self.rfile.read(length)
    store = self.__class__.store
    from .clip_encoder import encode_image, cosine_similarity
    from .gallery import _snowflake_ms

    query_vec = encode_image(raw)
    if not query_vec:
        self._send(400, "application/json", b'{"error":"could not encode image"}')
        return

    all_embs = store.get_all_embeddings()
    results = []
    for e in all_embs:
        sim = cosine_similarity(query_vec, e["embedding"])
        results.append({"user_id": e["user_id"], "filename": e["filename"], "score": sim})

    results.sort(key=lambda x: x["score"], reverse=True)
    results = results[:limit]

    items = []
    with store._conn() as conn:
        for r in results:
            row = conn.execute(
                "SELECT media_type, tweet_id FROM media WHERE user_id=? AND filename=?",
                (r["user_id"], r["filename"]),
            ).fetchone()
            if not row: continue
            t_norm = "video" if row["media_type"] in ("video", "animated_gif") else "image"
            ts = _snowflake_ms(row["tweet_id"]) if row["tweet_id"] else 0
            item = {"f": r["filename"], "t": t_norm, "uid": r["user_id"], "score": round(r["score"], 4)}
            if ts: item["ts"] = ts
            if row["tweet_id"]: item["tid"] = row["tweet_id"]
            items.append(item)

    body = json.dumps({"items": items}, separators=(",", ":")).encode("utf-8")
    self._send_json(body, head_only=head_only, etag=_etag_json(body))
```

添加向量计算端点：
```python
def _serve_api_compute_embeddings(self, head_only: bool = False) -> None:
    store = self.__class__.store
    count = store.compute_missing_embeddings()
    body = json.dumps({"computed": count}, separators=(",", ":")).encode()
    self._send_json(body, head_only=head_only)
```

- [ ] **步骤 2：验证**

运行：`python -c "from xdl.serve import serve; print('OK')"`

---

## 任务 9：为画廊前端添加搜索 UI

**覆盖：** 搜索 UI — 文本输入和图片上传

**文件：**
- 修改：`xdl/static/gallery.html`
- 修改：`xdl/static/gallery.css`
- 修改：`xdl/static/gallery.js`

- [ ] **步骤 1：在 `gallery.html` 中添加搜索浮层**

在 `#view-detail` div 之后、`<!-- Context menu -->` 之前添加：

```html
<!-- 搜索浮层 -->
<div id="search-overlay" style="display:none">
  <div id="search-panel">
    <div id="search-header">
      <span id="search-title">搜索媒体</span>
      <button id="search-close" onclick="closeSearch()">&#x2715;</button>
    </div>
    <div id="search-tabs">
      <button class="st active" data-st="text" onclick="switchSearchTab('text')">文搜图</button>
      <button class="st" data-st="image" onclick="switchSearchTab('image')">以图搜图</button>
    </div>
    <div id="search-text-panel">
      <input type="search" id="search-text-input" placeholder="输入关键词搜索图片…" oninput="onSearchInput(this.value)">
    </div>
    <div id="search-image-panel" style="display:none">
      <div id="search-drop-zone" onclick="document.getElementById('search-file-input').click()">
        <span id="search-drop-icon">&#8681;</span>
        <span id="search-drop-text">点击或拖拽图片到此处</span>
        <input type="file" id="search-file-input" accept="image/*" style="display:none" onchange="onSearchImageSelect(this)">
      </div>
      <img id="search-preview" style="display:none" alt="preview">
    </div>
    <div id="search-results"></div>
  </div>
</div>
```

在顶栏中添加搜索按钮：
```html
<button class="ft" id="search-btn" onclick="openSearch()" title="搜索媒体">搜索</button>
```

- [ ] **步骤 2：在 `gallery.css` 中添加搜索样式**

```css
/* ── 搜索浮层 ── */
#search-overlay{position:fixed;inset:0;background:rgba(0,0,0,.85);z-index:180;display:flex;align-items:flex-start;justify-content:center;padding-top:80px;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px)}
#search-panel{background:#0A0A0A;border:1px solid #1A1815;border-radius:20px;width:min(560px,calc(100vw - 32px));max-height:calc(100vh - 120px);overflow:hidden;box-shadow:0 32px 96px rgba(0,0,0,.9)}
#search-header{display:flex;align-items:center;justify-content:space-between;padding:16px 20px;border-bottom:1px solid #1A1815}
#search-title{font-size:16px;font-weight:700;color:#E8E0D0}
#search-close{background:rgba(255,255,255,.04);border:1px solid #1A1815;color:#7A7164;font-size:15px;cursor:pointer;padding:6px 12px;border-radius:8px;transition:all .2s}
#search-close:hover{background:rgba(255,255,255,.08);color:#E8E0D0}
#search-tabs{display:flex;gap:6px;padding:12px 20px;border-bottom:1px solid #1A1815}
#search-text-panel{padding:16px 20px}
#search-text-input{width:100%;background:#050505;border:1px solid #1A1815;border-radius:10px;color:#E8E0D0;padding:10px 16px;font-size:14px;outline:none;transition:all .2s}
#search-text-input:focus{border-color:#C9A84C;box-shadow:0 0 0 3px rgba(201,168,76,.08)}
#search-text-input::placeholder{color:#4A4035}
#search-image-panel{padding:16px 20px}
#search-drop-zone{border:2px dashed #1A1815;border-radius:12px;padding:40px;text-align:center;cursor:pointer;transition:all .2s}
#search-drop-zone:hover{border-color:#C9A84C;background:rgba(201,168,76,.02)}
#search-drop-icon{display:block;font-size:28px;color:#4A4035;margin-bottom:8px}
#search-drop-text{color:#7A7164;font-size:13px}
#search-preview{max-width:100%;max-height:200px;border-radius:8px;object-fit:contain;margin-top:12px}
#search-results{max-height:calc(100vh - 300px);overflow-y:auto;padding:0 20px 20px}
#search-results .media-grid{gap:3px}
```

- [ ] **步骤 3：在 `gallery.js` 中添加搜索函数**

在文件末尾添加：

```javascript
/* ═══════════════════════════════════════════════════════════════════════════
   搜索 — CLIP 向量检索（文本和图片）
   ═══════════════════════════════════════════════════════════════════════════ */
var _searchTab = 'text';
var _searchTimer = null;

function openSearch() {
  document.getElementById('search-overlay').style.display = 'flex';
  document.getElementById('search-text-input').value = '';
  document.getElementById('search-results').innerHTML = '';
  document.getElementById('search-preview').style.display = 'none';
  document.getElementById('search-drop-zone').style.display = '';
  document.getElementById('search-file-input').value = '';
  setTimeout(function() { document.getElementById('search-text-input').focus(); }, 100);
}

function closeSearch() {
  document.getElementById('search-overlay').style.display = 'none';
}

function switchSearchTab(tab) {
  _searchTab = tab;
  document.querySelectorAll('#search-tabs .st').forEach(function(b) {
    b.classList.toggle('active', b.dataset.st === tab);
  });
  document.getElementById('search-text-panel').style.display = tab === 'text' ? '' : 'none';
  document.getElementById('search-image-panel').style.display = tab === 'image' ? '' : 'none';
  document.getElementById('search-results').innerHTML = '';
}

function onSearchInput(q) {
  if (_searchTimer) clearTimeout(_searchTimer);
  _searchTimer = setTimeout(function() {
    _searchTimer = null;
    q = q.trim();
    if (!q) { document.getElementById('search-results').innerHTML = ''; return; }
    _showSearchLoading();
    fetch('/api/search?q=' + encodeURIComponent(q) + '&limit=100')
      .then(function(r) { return r.json(); })
      .then(function(data) { _renderSearchResults(data.items || []); })
      .catch(function() { _showSearchError(); });
  }, 400);
}

function onSearchImageSelect(input) {
  var file = input.files[0];
  if (!file) return;
  var reader = new FileReader();
  reader.onload = function(e) {
    var preview = document.getElementById('search-preview');
    preview.src = e.target.result;
    preview.style.display = 'block';
    document.getElementById('search-drop-zone').style.display = 'none';
    _searchByImage(file);
  };
  reader.readAsDataURL(file);
}

function _searchByImage(file) {
  _showSearchLoading();
  fetch('/api/search-image?limit=100', {
    method: 'POST',
    headers: {'Content-Type': file.type || 'application/octet-stream'},
    body: file,
  })
  .then(function(r) { return r.json(); })
  .then(function(data) { _renderSearchResults(data.items || []); })
  .catch(function() { _showSearchError(); });
}

function _showSearchLoading() {
  document.getElementById('search-results').innerHTML =
    '<div style="padding:40px;text-align:center;color:#7A7164">搜索中…</div>';
}

function _showSearchError() {
  document.getElementById('search-results').innerHTML =
    '<div style="padding:40px;text-align:center;color:#C43535">搜索失败</div>';
}

function _renderSearchResults(items) {
  var el = document.getElementById('search-results');
  if (items.length === 0) {
    el.innerHTML = '<div style="padding:40px;text-align:center;color:#7A7164">没有找到结果</div>';
    return;
  }
  var html = '<div class="media-grid">';
  items.forEach(function(item) {
    var u = {uid: item.uid};
    var thumbPath = _tpath(u, item.f);
    if (!thumbPath || !_THUMB_BASE) thumbPath = _mpath(u, item.f);
    var score = item.score ? Math.round(item.score * 100) : '';
    html += '<div class="media-item" onclick="openSearchResult(' + _hesc(JSON.stringify(JSON.stringify(item))) + ')">';
    html += '<img src="' + thumbPath + '" loading="lazy" alt="' + _hesc(item.f) + '">';
    if (item.t === 'video') html += '<div class="play-ov"></div>';
    if (score) {
      html += '<span class="media-item-date" style="opacity:1">相关度 ' + score + '%</span>';
    }
    html += '</div>';
  });
  html += '</div>';
  el.innerHTML = html;
}

function openSearchResult(jsonStr) {
  var item = JSON.parse(jsonStr);
  closeSearch();
  var u = _visibleUsers.find(function(v) { return v.uid === item.uid; });
  if (!u && _API_MODE) {
    _showUserByUid(item.uid, false);
    return;
  }
  if (u) {
    var idx = _visibleUsers.indexOf(u);
    showUser(idx, false);
  }
}
```

- [ ] **步骤 4：验证**

运行：`python -c "from xdl.gallery import build_gallery_html; html = build_gallery_html(); assert 'search-overlay' in html; print('OK')"`

---

## 任务 10：下载时自动计算 CLIP 向量

**覆盖：** 保存图片时自动计算向量

**文件：**
- 修改：`xdl/downloader.py`

- [ ] **步骤 1：保存图片后计算向量**

在 `store.save(item, data)` 调用之后添加：
```python
if store and item.media_type != "video":
    from .clip_encoder import encode_image
    emb = encode_image(data)
    if emb:
        store.save_embedding(item.author_id, item.filename, emb)
```

- [ ] **步骤 2：验证**

运行：`python -c "from xdl.downloader import download_all; print('OK')"`

---

## 任务 11：端到端验证

- [ ] **步骤 1：完整导入检查**

运行：`python -c "from xdl import __version__; print(__version__)"`
预期：`0.2.0`

- [ ] **步骤 2：CLI 帮助检查**

运行：`python -m xdl user --help` — 确认无 `--folder`，`--db` 必填。
运行：`python -m xdl export --help` — 确认显示参数。
运行：`python -m xdl compute-embeddings --help` — 确认显示 `DB_PATH` 参数。

- [ ] **步骤 3：画廊构建检查**

运行：`python -c "from xdl.gallery import build_gallery_html; html = build_gallery_html(); assert 'search-overlay' in html; print('OK')"`

- [ ] **步骤 4：向量存储检查**

运行：`python -c "from xdl.clip_encoder import encode_text; v = encode_text('测试'); print(len(v))"`
预期：`1024`（中文 CLIP 向量维度，float32 = 4096 字节）。
