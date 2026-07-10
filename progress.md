# xdl 项目更新进度

## 会话记录

- 2026-07-10：完成项目评审，创建 `task_plan.md` 和 `findings.md`。
- 2026-07-10：完成阶段一（工程基础）和阶段二（文档对齐）。

---

## 已完成工作

### 阶段一：工程基础

1. **依赖分层**
   - 将 `sentence-transformers` / `sqlite-vec` 移到 `[project.optional-dependencies]` 的 `ai` 扩展。
   - 新增 `dev` 扩展包含 `pytest`、`pytest-asyncio`、`ruff`。
   - `requirements.txt` 仅保留基础依赖，并注释说明 AI 扩展安装方式。

2. **代码适配（优雅降级）**
   - `xdl/clip_encoder.py` 对 `numpy` 和 `sentence-transformers` 增加 `ImportError`  guard，缺少 AI 依赖时抛出清晰提示。
   - `xdl/store.py` 已有 `sqlite-vec` 可选加载逻辑，无需改动。

3. **仓库清理**
   - 删除并取消跟踪 4 个 scratch 文件：`_t_fav.js`、`_t_thumbs.py`、`_test_merge.py`、`_test_merge2.py`。
   - 修复 `.gitignore` 中重复的 `!xdl/static/dist/` 条目。
   - 版本号 `0.2.0` → `0.3.0`（`pyproject.toml` + `xdl/__init__.py`）。
   - 使用 `ruff check . --fix` 修复并手动清理 55 个 lint 错误，涉及大量导入排序、未使用变量、冗余 f-string 等。
   - 修复 `xdl/store.py` 中 `user_stats` 回填在 legacy DB 缺少 `downloaded_at` 列时崩溃的 bug。
   - 修复 `xdl/phash.py` 中 Pillow `getdata()` 弃用警告，改用 `get_flattened_data()`。

4. **测试与 CI**
   - 新增 `tests/` 目录：
     - `test_media_parser.py`：photo/video/gif/多图/转推/引用/可见性包装器/safe_name。
     - `test_client.py`：TimelineTimelineItem / TimelineTimelineModule / TimelineAddToModule / cursor。
     - `test_phash.py`：SHA-256、dHash、汉明距离、UnionFind。
     - `test_store.py`：schema 表、schema version、user_stats 触发器、is_done、upsert_user、v0→最新迁移。
     - `test_smoke.py`：版本、CLI 命令加载、无 AI 依赖时 clip_encoder 可导入且调用时给出清晰错误。
   - 新增 `.github/workflows/ci.yml`：在 Python 3.10/3.11/3.12 × ubuntu/windows/macos 运行 ruff + pytest，并验证基础安装不安装 torch/sentence-transformers；单独 job 验证 AI 扩展可正常导入。

### 阶段二：文档对齐

1. **README.md**
   - 功能表新增 AI 语义搜索、去重、导入文件夹、合并 DB、导出、Vacuum。
   - 更新“内置画廊”描述为 Vue-based。
   - 环境要求与安装说明增加 AI 扩展（`pip install -e ".[ai]"`）。
   - 其他命令列表补全新命令。
   - 存储模式表修正 folder 模式画廊、`xdl serve` 不再支持 folder 模式等描述。
   - 项目结构增加 `frontend/`、`tests/`、`clip_encoder.py`、`phash.py` 以及 6 个新增命令。
   - 版本徽章 `0.2.0` → `0.3.0`。

2. **README.zh-CN.md**
   - 版本徽章同步更新为 `0.3.0`。

3. **AGENTS.md**
   - 安装说明增加 `[ai]` 和 `[dev]` 扩展。
   - 开发命令从“无测试/CI”改为 `ruff check .` / `pytest -v`，并说明 GitHub Actions。
   - 关键模块表新增 `clip_encoder.py`、`phash.py`；更新 `store.py`、`serve.py` 描述。
   - 新增“Additional commands”表列出 6 个新增命令。

4. **CHANGELOG.md**
   - 将 `[Unreleased]` 重命名为 `[0.3.0]` 并补充日期。
   - 新增段落：Vue 3 SPA 前端、REST API、任务执行、AI 语义搜索、去重、新命令、测试/CI、依赖分层。
   - 更新底部对比链接为 `v0.3.0`。

---

## 验证结果

- `pip show x-downloader` 的 `Requires` 仅包含基础依赖：`aiofiles, click, httpx, Pillow, python-dotenv, rich`。无 `torch` / `sentence-transformers` / `sqlite-vec`。
- `ruff check .` 通过。
- `pytest -v` 通过：37 passed, 1 skipped（skip 是因为当前环境已安装 numpy，CI 基础安装会执行该用例）。
- `python -m xdl --help` 正常显示所有命令。

---

## 剩余建议（阶段三 / 阶段四）

- 将 `download_one` 中每次调用 `_validated_config()` 改为参数传入，减少热路径磁盘 I/O。
- 将 `serve.py` 和 `store.py` 大文件拆分。
- 改善 `downloader.py` 中 `except Exception: pass` 的可见性。
- 完善前端 AI 搜索和去重交互体验。
- 考虑发布到 PyPI。

---

## 遇到的错误

| 错误 | 原因 | 解决 |
|------|------|------|
| ruff 报 55 个 lint 错误 | 历史代码未跑 lint | `ruff check . --fix` + 手动修复 E701/E401/F821/F841 |
| `test_compute_dhash_different_images` 失败 | 纯色图 dHash 为 0 | 改用随机噪声图 |
| `test_migration_from_v0_to_latest` 失败 | 旧版 DB 缺少 `downloaded_at` | 在 `store.py` 回填前检查列是否存在 |
| Pillow `getdata()` 弃用警告 | 使用 Pillow 14 将移除的方法 | 改用 `get_flattened_data()` |
| pytest-asyncio 警告 | 默认 loop scope 未设置 | 在 `pyproject.toml` 设置 `asyncio_default_fixture_loop_scope = "function"` |
