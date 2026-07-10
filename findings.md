# xdl 项目评审发现

## 项目现状

xdl 已从一个简单的 CLI 下载工具扩展为一个包含完整后端、REST API、Vue 3 SPA 前端、AI 语义搜索和去重功能的系统。代码质量整体较高，但工程实践（测试、CI、文档）明显滞后于功能增长速度。

---

## 核心优势

- 全链路异步（asyncio + httpx），CPU 任务正确用 `asyncio.to_thread()` 卸载
- 下载引擎使用有界生产者/消费者，避免大规模协程和内存泄漏
- 原子写入（`.part` → rename）保证断点安全
- 重试逻辑区分 429 / 5xx / 400 / 401 / 网络错误，提供可操作提示
- SQLite 使用 WAL、合理 PRAGMA、线程本地连接、schema 迁移、触发器维护聚合缓存
- 服务器绑定 `127.0.0.1`，子进程命令用 argv 列表避免 shell 注入
- `_feed.py` 的 `run_feed` + `FeedSpec` 有效消除了 user/likes 命令的重复逻辑
- `media_parser.py` 递归处理转推/引用，并防止循环

---

## 关键问题

### 依赖过重

`pyproject.toml` 将 `sentence-transformers` 和 `sqlite-vec` 作为硬依赖。`sentence-transformers` 会拉入 PyTorch（约 2GB+），使得只想下载媒体的用户必须安装完整机器学习栈。

### 零测试与零 CI

AGENTS.md 明确说明没有测试、lint、type checking 或 CI。仓库中有 4 个被跟踪的 scratch 文件（`_t_fav.js`、`_t_thumbs.py`、`_test_merge.py`、`_test_merge2.py`），其中 `_test_merge.py` 为空。

### 文档严重滞后

- README 功能表未包含语义搜索、去重、导出、vacuum、import-folder、merge-db、compute-embeddings、Vue 前端、任务执行 API
- AGENTS.md 模块表缺少 `clip_encoder.py`、`phash.py` 和 6 个新增命令文件
- `requirements.txt` 缺少 `sentence-transformers` 和 `sqlite-vec`，与 `pyproject.toml` 不一致
- README 项目结构未反映 `frontend/` 目录
- README 存储模式表仍称 folder 模式支持基础画廊，但 `serve.py:1206` 已提示不再支持
- `pyproject.toml` 的 GitHub URL 仍为 `yourusername/x-downloader` 占位符

### 热路径性能问题

`downloader.py:274` 在每次下载时调用 `_validated_config()`，会重复读取 `.env` 和 `~/.x-downloader/config.json`。批量下载时造成大量不必要的磁盘 I/O。

### 文件规模过大

- `serve.py`：1233 行，59 个符号，单个 handler 类包含 30+ 方法
- `store.py`：SQL DDL、迁移、CRUD、向量索引、去重、embedding 全部集中在一个类

### 静默异常吞没

`downloader.py` 中多处 `except Exception: pass` 完全吞掉 hash 计算和 CLIP embedding 生成错误，导致用户无感知且功能可能悄悄失效。

### 杂项

- `.gitignore` 中 `!xdl/static/dist/` 重复出现
- `client.py:437` 在函数内 `import random as _random`
- 版本号仍停在 0.2.0，但功能已足够 0.3.0

---

## 风险评级

| 问题 | 风险 | 建议优先级 |
|------|------|------------|
| 重依赖未分层 | 高 | 立即处理 |
| 零测试/零 CI | 高 | 立即处理 |
| 文档滞后 | 高 | 阶段二 |
| 热路径性能 | 中 | 阶段三 |
| 文件过大 | 中 | 阶段三（可选） |
| 静默异常 | 中 | 阶段三 |
| 杂项清理 | 低 | 阶段一 |
