# xdl 新功能实施计划

## 功能清单

| # | 功能 | 说明 |
|---|------|------|
| #29 | 推文文本保存 | 下载媒体时保存推文正文，gallery 中可查看 |
| #30 | 用户资料缓存 | 保存头像、简介、粉丝数等，gallery 展示资料卡 |
| #18 | 语义去重 | 基于 CLIP 向量相似度发现内容相同但像素不同的图片 |
| #25 | 桌面通知 | 下载完成或 cookie 过期时推送系统通知 |

## 实施顺序

```
#29 + #30  (合并为一次 schema 迁移 v3->v4，新增 tweets 表 + users 表扩展)
    |
    v
#18 语义去重 (无 schema 变更)
#25 桌面通知 (无 schema 变更，与 #18 独立，可并行)
```

---

## #29 + #30 推文文本 & 用户资料缓存（合并迁移）

### 目标

- 下载媒体时同时保存推文正文文本（一条推文多张图只存一次）
- 保存用户头像 URL、简介、粉丝/关注数等资料
- gallery 中展示推文文本和用户资料卡

### Schema 变更（v3 -> v4，一次迁移）

```sql
-- 新增 tweets 表（推文文本只存一次，不冗余到 media 表）
CREATE TABLE IF NOT EXISTS tweets (
    tweet_id   TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    text       TEXT,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tweets_user ON tweets(user_id);

-- users 表扩展（用户资料缓存）
ALTER TABLE users ADD COLUMN avatar_url TEXT;
ALTER TABLE users ADD COLUMN bio TEXT;
ALTER TABLE users ADD COLUMN followers_count INTEGER;
ALTER TABLE users ADD COLUMN following_count INTEGER;
ALTER TABLE users ADD COLUMN profile_cached_at TEXT;
```

设计要点：
- 推文文本存在独立 `tweets` 表中，一条推文多张图只写一次，`media` 表通过 `tweet_id` JOIN 获取
- 已有 `idx_media_tweet` 索引，LEFT JOIN 几乎无开销
- `tweets` 表未来可扩展 `like_count`/`retweet_count` 等推文级元数据
- 头像存 URL 不存 BLOB，前端 `<img>` 直接加载 X CDN（不需鉴权）

### 改动清单

#### 后端

| 文件 | 改动 |
|------|------|
| `xdl/store.py:30` | `_SCHEMA_VERSION = 3` -> `4` |
| `xdl/store.py:118` | `_setup()` 的 `CREATE TABLE` 块：新增 `tweets` 表定义；`users` 表 CREATE 增加 5 个新列 |
| `xdl/store.py:217` | 新增 `if version < 4` migration 块：创建 `tweets` 表 + 索引；`users` 表 `ALTER TABLE ADD COLUMN`（带 `PRAGMA table_info` 防护已存在的列） |
| `xdl/store.py` | 新增方法 `upsert_tweet(tweet_id, user_id, text, created_at) -> None`：`INSERT OR IGNORE` |
| `xdl/store.py` | 新增方法 `get_tweet(tweet_id) -> dict \| None` |
| `xdl/store.py:361` | `upsert_user()` 签名增加 `profile: dict \| None = None`，INSERT/UPDATE 含新列 |
| `xdl/store.py:380` | `get_user()` SELECT 增加新列 |
| `xdl/store.py:458+` | `list_all_users` / `list_users_with_previews` / `list_users_paginated` SELECT 增加新列 |
| `xdl/store.py:628+` | `list_media` / `list_media_with_thumbs` / `list_media_paginated` 增加 `LEFT JOIN tweets t ON m.tweet_id = t.tweet_id`，SELECT 增加 `t.text AS tweet_text` |
| `xdl/store.py:389` | `save()` 在写入 media 后，调用 `upsert_tweet(item.tweet_id, item.author_id, item.tweet_text, ...)` |
| `xdl/media_parser.py:10` | `MediaItem` dataclass 新增 `tweet_text: str = ""` 和 `tweet_created_at: str = ""` |
| `xdl/media_parser.py:88` | `_extract_media_from_tweet` 从 `legacy.full_text` 提取推文文本，从 `legacy.created_at` 提取时间，赋给每个 MediaItem |
| `xdl/client.py:133` | `get_user_id()` 返回值从 `tuple[str, str, str]` 改为 `tuple[str, str, str, dict]`，第四元素为 profile dict（含 `avatar_url`/`bio`/`followers_count`/`following_count`），从 `result.legacy` 提取 |
| `xdl/client.py:165` | `get_me()` 同样扩展返回值，提取 profile |
| `xdl/commands/_feed.py` | `resolve()` 回调中拿到 profile 后调用 `store.upsert_user(..., profile=profile)` |
| `xdl/commands/user.py` | `resolve` 回调更新，适配 `get_user_id` 新返回值，透传 profile |
| `xdl/commands/likes.py` | `resolve` 回调更新，适配 `get_me` 新返回值，透传 profile |
| `xdl/commands/tweet.py` | 适配 `MediaItem.tweet_text`，调用 `store.save()` 时透传；`save_raw` 调用补充 `tweet_text` |
| `xdl/commands/archive.py` | `save_raw` 调用补充 `tweet_text`（如 like.js 含文本） |
| `xdl/serve.py` | `_serve_api_users` 返回增加 `avatar_url`/`bio`/`followers_count` 等；`_serve_api_media` 返回增加 `tweet_text` |
| `xdl/serve.py` | 新增 `GET /api/tweet/<tweet_id>` 端点（可选，返回完整推文信息） |

#### 前端

| 文件 | 改动 |
|------|------|
| `frontend/src/components/UserList.vue` | 用户卡片展示头像、简介、粉丝数 |
| `frontend/src/components/UserDetail.vue` | 详情页头部展示头像和简介 |
| `frontend/src/components/Lightbox.vue` | 底部展示推文文本（如有） |
| `frontend/src/components/MediaGrid.vue` | 右键菜单"查看推文"展示文本（或 lightbox 中展示） |

#### 测试

| 文件 | 改动 |
|------|------|
| `tests/test_media_parser.py` | 验证 `tweet_text` 和 `tweet_created_at` 正确提取 |
| `tests/test_store.py` | 验证 v4 migration、tweets 表 CRUD、profile 存取、list_media 返回 tweet_text |

### 关键设计点

- **`get_user_id` 返回值变更**：从 `tuple[str, str, str]` -> `tuple[str, str, str, dict]`。3 个调用方（`_feed.py`、`user.py`、`likes.py`）需同步更新解包。
- **`save()` 时机**：下载时 MediaItem 已含 `tweet_text`，`save()` 内部调用 `upsert_tweet()` 写入 tweets 表（`INSERT OR IGNORE`，同推文多图只写一次）。
- **`save_raw()` 时机**：archive/tweet 命令不走 MediaItem 流程，需在 `save_raw()` 中增加可选 `tweet_text` 参数，内部同样调用 `upsert_tweet()`。
- **推文文本内容**：`legacy.full_text` 含 t.co 短链接，先原样存储，前端展示时可选择展开为原始 URL（`legacy.entities.urls` 中有映射）。

---

## #18 语义去重

### 目标

基于 CLIP 向量相似度发现"内容相同但像素不同"的图片（不同裁剪、不同水印、不同分辨率），补充现有 dHash 的不足。

### 改动清单

| 文件 | 改动 |
|------|------|
| `xdl/store.py` | 新增 `find_semantic_duplicates(threshold=0.95) -> list[dict]`：取 `get_all_embeddings_with_meta()`，numpy 构建 (N, D) 矩阵，计算 `embeddings @ embeddings.T` 得 N×N 相似度矩阵，找 `sim > threshold` 的对，用 UnionFind 分组，返回结构同 `find_near_duplicates`（`type: "semantic"`） |
| `xdl/store.py` | `get_duplicate_stats()` 增加语义去重计数 |
| `xdl/serve.py` | 新增 `GET /api/dedupe/semantic?threshold=0.95` 端点，复用现有 `_serve_api_dedupe_near` 模式 |
| `xdl/commands/dedupe.py` | 增加 `--semantic` flag，`--threshold` 在语义模式下范围 0.90-1.00（近重复模式仍为 0-64） |
| `frontend/src/components/DedupePage.vue` | mode 选项增加 `semantic`；threshold 输入根据模式切换范围 |
| `tests/test_store.py` | 验证语义去重分组逻辑 |

### 关键设计点

- **性能**：N×N 矩阵，N=10000 时约 400MB float32（512×10000 -> 10000×10000）。N>2000 时分批处理（每批 2000 行切片计算）。
- **与 dHash 互补**：dHash 捕获像素级重复和轻微编辑；CLIP 语义去重捕获不同裁剪/分辨率/水印的内容重复。UI 中作为第三种模式并列。
- **numpy 实现**：
  ```python
  # embeddings: (N, D) matrix, all L2-normalized
  sim_matrix = embeddings @ embeddings.T  # (N, N)
  np.fill_diagonal(sim_matrix, 0.0)  # 排除自身
  pairs = np.argwhere(sim_matrix > threshold)
  # UnionFind 分组（复用 phash._UnionFind）
  ```
- **删除流程**：复用现有 `/api/dedupe` DELETE 端点，前端逻辑无需改动。
- **依赖**：需要先 `compute-embeddings`，无 embedding 的图片不参与语义去重。

---

## #25 桌面通知

### 目标

下载完成或 cookie 过期时推送系统通知。

### 改动清单

| 文件 | 改动 |
|------|------|
| **新增** `xdl/notify.py` | `notify(title: str, message: str) -> None`：跨平台桌面通知，Windows 用 PowerShell toast / `msg`；macOS 用 `osascript`；Linux 用 `notify-send`；全部 `try/except` 静默降级到 console |
| `xdl/notify.py` | `notify_download_complete(downloaded: int, skipped: int, user: str) -> None`：封装下载完成通知 |
| `xdl/notify.py` | `notify_cookie_expired() -> None`：封装 cookie 过期通知 |
| `xdl/_helpers.py` | `_print_done()` 末尾调用 `notify_download_complete()` |
| `xdl/commands/doctor.py` | 检测到 cookie 失效时调用 `notify_cookie_expired()` |
| `xdl/config.py` | 新增 `notify` 配置项（默认 `True`） |
| `xdl/commands/config.py` | 增加 `--notify/--no-notify` 选项 |
| `tests/` | 新增 `test_notify.py`：mock subprocess 验证调用逻辑 |

### 关键设计点

- **零第三方依赖**：纯 stdlib `subprocess` 实现，不引入 `plyer` 等。
  - Windows: `subprocess.run(["powershell", "-Command", "..."])` 调用 toast 通知
  - macOS: `subprocess.run(["osascript", "-e", ...])`
  - Linux: `subprocess.run(["notify-send", ...])`
  - 全部包裹 `try/except`，失败静默不报错
- **配置控制**：`config.json` 中 `"notify": false` 可全局关闭。每次调用 `notify()` 前检查 `_validated_config().get("notify", True)`。
- **通知频率**：仅整批下载完成时通知一次，不逐文件通知。
- **异步安全**：`notify()` 是同步函数，在 `_print_done`（同步上下文）中调用。

---

## 工作量估算

| 功能 | 新增文件 | 修改文件 | 估行数 | schema |
|------|---------|---------|-------|--------|
| #29+#30 | 0 | ~14 | ~350 | v3->v4 一次（tweets 表 + users 扩展） |
| #18 | 0 | ~5 | ~150 | 无 |
| #25 | 1 | ~4 | ~120 | 无 |
| **合计** | **1** | **~23** | **~620** | 1 次迁移 |

---

## 验证步骤

每个功能完成后：

```bash
ruff check .          # lint
pytest -v             # 测试
python -c "from xdl import __version__; print(__version__)"  # import 检查
```

全部完成后手动 smoke test：

```bash
xdl doctor                        # 凭证检查 + 通知
xdl user <username> --limit 5     # 下载 + 推文文本/用户资料写入
xdl serve gallery.db              # gallery 展示推文文本/用户资料卡
xdl dedupe gallery.db --semantic  # 语义去重
```

## 补充功能：刷新推文元数据

### 目标

- 提供接口/命令获取数据库中所有已记录的推文 ID，并可选从 X 重新抓取最新文本/时间更新 `tweets` 表。
- 已有推文文本时，通过参数控制是否覆盖（默认只回填缺失内容）。

### 接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `GET /api/tweets` | GET | 列出数据库中所有推文 ID，返回 `tid`/`uid`/`has_text` |
| `/api/task/start` 任务 `refresh-tweets` | POST | 后台刷新推文元数据，参数 `update_existing`/`limit` |

### CLI 命令

```bash
# 仅回填缺失的推文文本
xdl refresh-tweets gallery.db

# 强制覆盖已有推文文本
xdl refresh-tweets gallery.db --update-existing

# 限制处理数量
xdl refresh-tweets gallery.db --limit 100
```

### 改动清单

| 文件 | 改动 |
|------|------|
| `xdl/store.py` | `upsert_tweet()` 增加 `update_existing` 参数；新增 `list_tweet_ids()` / `count_tweets_missing_text()` |
| **新增** `xdl/commands/refresh_tweets.py` | `xdl refresh-tweets` 命令实现 |
| `xdl/cli.py` | 注册 `cmd_refresh_tweets` |
| `xdl/serve.py` | 新增 `GET /api/tweets`；`_build_task_argv` 增加 `refresh-tweets` 任务类型 |
| `tests/test_store.py` | 新增 `test_upsert_tweet_update_existing` / `test_list_tweet_ids` / `test_count_tweets_missing_text` |

### 实现要点

- 从 `media` 表去重获取所有 `tweet_id`。
- 默认只处理 `has_text == false` 的推文；加 `--update-existing` 才覆盖全部。
- 使用 `asyncio.Semaphore` 控制并发，每条推文请求后 `await asyncio.sleep(delay)` 避免限流。
- 复用 `XClient.fetch_tweet()` 获取单条推文内容。
- 支持通过 `xdl serve` 的任务系统后台执行。

### 验证

```bash
ruff check .
pytest -v
python -c "from xdl import __version__; print(__version__)"
```
