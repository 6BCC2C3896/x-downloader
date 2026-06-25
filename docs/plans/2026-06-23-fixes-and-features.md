# xdl 修复与功能计划

> 生成于 2026-06-23。基于对 `xdl/` 全模块 + `frontend/` + `docs/compose/plans/` 的审计。

## 项目核心

`xdl` 是基于浏览器 Cookie 认证的 X/Twitter 媒体下载器（Python 3.10+ / asyncio / httpx / click / rich）。当前 0.2.0，已简化为 **SQLite-only** 存储 + 内置 HTTP 画廊 + CLIP 向量搜索。前端正从原生 JS（`xdl/static/gallery.*`）向 **Vue 3 + Vite + Pinia** 重构（`frontend/` 骨架完成，`dist/` 已构建）。

数据流：`cli.py` → `commands/_feed.py` → `client.py`（GraphQL 分页）→ `media_parser.py` → `downloader.py`（并发下载 + ffmpeg 缩略图 + CLIP 向量）→ `store.py`（SQLite BLOB）→ `serve.py`（HTTP 画廊 + 搜索 API）。

---

## 一、优化计划

### P0 — 正确性 / 数据安全

| # | 问题 | 位置 | 方案 | 状态 |
|---|---|---|---|---|
| O1 ✅ | 转推/引用推文媒体被静默丢弃 | `xdl/media_parser.py` | 递归解析 retweet/quote 内层 tweet | ☐ |
| O2 ✅ | `_feed.py`/`tweet.py` 不调 `store.close_all()` | `xdl/commands/_feed.py:90`, `tweet.py:129` | `try/finally: store.close_all()` | ☐ |
| O3 ✅ | Ctrl+C 留半截文件，resume 误判完成 | `_feed.py:222`, `downloader.py:136` | 写 `.part`，完成后 rename | ☐ |
| O4 ✅ | 网络层错误零重试 | `xdl/client.py:498` | 对 `RequestError` 有限重试 + jitter | ☐ |
| O5 ✅ | `merge_from` 后 `user_stats` 不一致 | `xdl/store.py:826` | merge 后自动 `rebuild_user_stats()` | ☐ |
| O6 ✅ | `delete_user` 留孤儿 embedding | `xdl/store.py:624` | 加 `DELETE FROM image_embeddings` | ☐ |
| O7 ✅ | 搜索 N+1 查询 + 纯 Python 循环算余弦 | `xdl/serve.py:729-753, 796-820` | 矩阵化 `matrix @ query_vec` + 批量补元数据 | ☐ |
| O8 ✅ | CLIP 推理阻塞事件循环/HTTP 线程 | `downloader.py:165`, `serve.py:728, 791` | downloader 用 `asyncio.to_thread`；serve 用线程池 | ☐ |
| O9 ✅ | 429 不读 `Retry-After` | `xdl/client.py:442-446` | 解析 `Retry-After`（整数秒 + HTTP-date） | ☐ |
| O10 ✅ | 大视频全量入内存 | `xdl/downloader.py:59-61` | `http.stream()` + `aiter_bytes()` | ☐ |
| O11 ✅ | `download_all` 一次性建全部 task | `xdl/downloader.py:295` | bounded producer/consumer | ☐ |
| O12 | `compute_missing_embeddings` 长事务 | `xdl/store.py:762-781` | 每 100 行 commit | ☐ |
| O13 | `merge_from` 逐行 INSERT | `xdl/store.py:807-856` | `executemany` + 分块 | ☐ |
| O14 | `_conn()` 只读操作也 commit | `xdl/store.py:79` | 读路径不 commit | ☐ |

### P1 — 体验 / 可观察性

| # | 问题 | 位置 | 方案 | 状态 |
|---|---|---|---|---|
| O15 | 限流时无倒计时 | `_feed.py:151-176` | 状态行显示倒计时 | ☐ |
| O16 ✅ | 下载失败被静默吞 | `_feed.py:159` | 累计失败计数显示 | ☐ |
| O17 | `_generate_thumb` 全异常静默 | `downloader.py:106-107` | debug 日志 + 阈值告警 | ☐ |
| O18 ✅ | `scanned` 计数语义模糊 | `_feed.py:219` | 区分扫描/媒体/完成 | ☑ |
| O19 | 无 ETA / 吞吐量 | `_feed.py` | 速率 + ETA | ☐ |
| O20 ✅ | `url = f"{base}?name=orig"` 不健壮 | `media_parser.py:70` | `urlsplit` + 合并 query | ☐ |
| O21 | `User-Agent` 硬编码 Chrome 124 | `xdl/auth.py:15-18` | 配置化 | ☐ |
| O22 | 无 `busy_timeout` | `xdl/store.py:41` | `PRAGMA busy_timeout=5000` | ☐ |
| O23 ✅ | 从不 checkpoint WAL | `xdl/store.py` | `close_all()` 时 checkpoint | ☐ |
| O24 ✅ | `Retry-After` 不支持 HTTP-date | `downloader.py:65-66` | `parsedate_to_datetime` | ☐ |

### P2 — 架构 / 可维护性

| # | 问题 | 方案 | 状态 |
|---|---|---|---|
| O25 | `_feed.py` 保留 folder 死代码 | 清理 + 移除 `config.py:44` `storage_mode` | ☐ |
| O26 ✅ | 无 schema 版本管理 | `settings.schema_version` + 迁移 | ☑ |
| O27 ✅ | `image_embeddings` 无维度元数据 | 加 `dim` 列或 settings 记录 | ☑ |
| O28 ✅ | 旧 `gallery.*` 与 Vue 版并存 | Vue 稳定后删旧版 | ☐ |
| O29 ✅ | `animated_gif` 选首 variant，`video` 选最高码率 — 不一致 | 统一最高质量 | ☐ |
| O30 ✅ | 无 `VACUUM` 命令 | `xdl vacuum <db>` | ☐ |
| O31 | 无 Content-Length 校验 | 下载完校验字节数 | ☐ |
| O32 | 无 HTTP Range 断点续传 | 大视频 Range 续传 | ☐ |

---

## 二、新功能计划

### 已在进行中（`docs/compose/plans/`）

| # | 功能 | 状态 |
|---|---|---|
| F1 | Vue 3 前端重构 | ✅ 已完成（dist/ 已构建纳入 git，旧 gallery.* 已删除） |
| F2 | CLIP 文搜图 / 以图搜图 | ✅ 已实现 + 已优化（O7 矩阵化 + O8 线程化） |
| F3 | `xdl export`（DB → 文件夹） | ✅ 已实现 |
| F4 | `xdl compute-embeddings` | ✅ 已实现 |
| F5 | `xdl update-ids` | ✅ 已实现 |

### 新增建议

#### 下载能力

| # | 功能 | 要点 |
|---|---|---|
| N1 ✅ | 转推/引用推文媒体下载（配合 O1） | `--no-retweets`/`--no-quotes` 开关 |
| N2 | `xdl followees` — 关注列表媒体 | 复用 `_feed.py` |
| N3 | `xdl list <list_id>` — X List 媒体 | 新 GraphQL endpoint + FeedSpec |
| N4 | `xdl schedule` — 定时增量更新 | cron-like 或 daemon |
| N5 | `--since`/`--until` 时间范围 | 基于 snowflake 时间戳 |
| N6 | `--min-size`/`--max-size` | 查 Content-Length |
| N7 | alt text / 媒体元数据抽取 | 存 `alt_text`/`width`/`height`/`duration_millis` |
| N8 | 去重（按内容哈希） | 存 `sha256` + 唯一索引 |

#### 画廊 / 浏览

| # | 功能 | 要点 |
|---|---|---|
| N9 | 日期范围筛选器 | date picker + `ts` 过滤 |
| N10 | masonry 瀑布流 | CSS masonry 或 JS |
| N11 | 幻灯片模式 | `Space` 播放/暂停 |
| N12 | 缩放 / 平移 | wheel zoom + drag pan |
| N13 | 全屏模式 | `requestFullscreen()` |
| N14 | 键盘快捷键扩展 | `J/K`/`G`/`D`/`S`/`R` |
| N15 | 标签 / 评分系统 | 新表 + 画廊筛选 |
| N16 | 批量下载/重下载选中项 | zip 导出或重触发 |
| N17 ✅ | 重复图片检测 | SHA-256 精确 + dHash 感知，CLI + serve API + Vue 去重页面 |
| N18 | EXIF / 文件信息侧栏 | lightbox 侧栏 |
| N19 | 暗/亮主题切换 | CSS 变量 |
| N20 | 移动端适配 | 响应式断点 |
| N21 | 无障碍（ARIA / 屏幕阅读器） | `aria-label`/`role`/focus trap |
| N22 | 搜索结果定位高亮 | Vue plan 任务 7 |
| N23 | 剪切板粘贴搜图 | Vue plan 任务 6，`useClipboard` |

#### 搜索 / 检索

| # | 功能 | 要点 |
|---|---|---|
| N24 | 向量检索性能优化（配合 O7） | 矩阵化 + sqlite-vec（或 faiss）索引 |
| N25 | 混合搜索 | 文本+图片+用户名+日期 融合 |
| N26 | 搜索历史 / 收藏搜索 | localStorage |
| N27 | 按颜色 / 主色调筛选 | 预计算 dominant color |
| N28 | OCR 文字搜索 | easyocr/tesseract，存 `ocr_text` |

#### 数据管理

| # | 功能 | 要点 |
|---|---|---|
| N29 ✅ | `xdl vacuum <db>` | `VACUUM` + `ANALYZE`，带扫描/确认/预估耗时，低碎片时建议 WAL 合并 |
| N30 ✅ | `xdl dedupe <db>` | SHA-256 + dHash 双层检测，CLI + serve API + Vue 去重页面 |
| N31 | `xdl stats` 增强 | 月度/用户分布图 |
| N32 | 导出为 zip / tar | `xdl export --format zip` |
| N33 | DB 加密 | SQLCipher 可选依赖 |
| N34 | 多 DB 合并 UI | 画廊内触发 merge-db |

#### 认证 / 运维

| # | 功能 | 要点 |
|---|---|---|
| N35 | ct0 自动轮转 | 读 `Set-Cookie` 更新 |
| N36 | `xdl doctor` 预检 | `user`/`likes` 启动前 ping |
| N37 | Cookie 过期告警 | 401 时明确指引 |
| N38 | 多账号支持 | config 存多组 token，`--account` 选择 |

---

## 三、优先级

**第一批（高价值低成本）：** O1+N1, O2, O3, O5, O6, O16, O20
**第二批（性能）：** O7+O8, O10+O11, O4
**第三批（Vue 收尾）：** F1, N22, N23
**第四批（功能扩展）：** N5+N9, N14+N12, N29+N30, N4

---

## 进度日志

### 2026-06-23
- 创建本计划文档
- 完成第一批 + 第二批修复（全部验证通过）：

**第一批（正确性/数据安全）：**
- ✅ O1+N1: `media_parser.py` 递归解析 retweet/quote 媒体（默认包含，不再静默丢弃）；`user` 命令加 `--no-retweets`/`--no-quotes` 开关
- ✅ O2: `_feed.py` 和 `tweet.py` 提取 inner 函数 + `try/finally: store.close_all()`，修复连接泄漏
- ✅ O3: `downloader.py` folder 模式写 `.part` 临时文件 + `os.replace` 原子重命名，resume 时清理 stale `.part`
- ✅ O5: `store.py` `merge_from` 后自动调 `rebuild_user_stats()`
- ✅ O6: `store.py` `delete_user`/`delete_media` 同时清 `image_embeddings`
- ✅ O16: `_feed.py` 状态行显示失败计数（红色 `N fail`）
- ✅ O20: `media_parser.py` `_orig_image_url` 用 `urlsplit` 合并 query，不再拼出畸形 URL
- ✅ O29: `animated_gif` 改为选最高码率（与 `video` 一致）

**第二批（性能）：**
- ✅ O7: `clip_encoder.py` 加 `cosine_similarity_batch`（单次矩阵乘）；`store.py` 加 `get_all_embeddings_with_meta`（SQL JOIN 消除 N+1）；`serve.py` 搜索改用矩阵化 + `np.argsort`
- ✅ O8: `serve.py` 搜索用 `ThreadPoolExecutor` 跑 CLIP 推理（不阻塞 http.server）；`downloader.py` `encode_image` 用 `asyncio.to_thread`
- ✅ O11: `downloader.py` `download_all` 改 bounded producer/consumer（N workers + `asyncio.Queue`），10k 项不再同时创建 10k 协程
- ✅ O4: `client.py` `_get` 对 `httpx.RequestError` 有限重试（指数退避 + jitter），不再因单次网络抖动毁掉整次扫描
- ✅ O9: `client.py` 429 现在读 `Retry-After` 头
- ✅ O10: `downloader.py` `fetch_bytes` 改用 `http.stream` + `aiter_bytes` 分块读取（避免 `resp.content` 双重缓冲）；新增 `fetch_to_file` 直接流式写盘（folder 模式大视频不进内存）
- ✅ O11: `downloader.py` `download_all` 改 bounded producer/consumer（N workers + `asyncio.Queue`），10k 项不再同时创建 10k 协程
- ✅ O24: `downloader.py` `_parse_retry_after` 支持整数秒 + HTTP-date 格式（RFC 7231）
- ✅ P2 抖动: 5xx 退避加 ±25% jitter

**验证：** 全模块导入 OK、CLI `--help` 显示新开关、`media_parser` 功能测试通过（retweet/quote/URL 合并/最高码率）、store 测试通过（O5/O6/O7）、CLIP 批量相似度测试通过、bounded queue 测试通过、client 网络重试测试通过。

### 2026-06-23 (续) — O28 + O30

**O28: 移除旧 vanilla JS 画廊，Vue dist 纳入版本控制**
- ✅ `.gitignore` 加 `!xdl/static/dist/` 例外，Vue 构建产物纳入 git
- ✅ 删除 `xdl/static/gallery.html`（7743B）、`gallery.css`（27817B）、`gallery.js`（85097B）—— 共 ~120KB 旧前端
- ✅ `gallery.py` 精简为仅保留 `_snowflake_ms()` + `generate_gallery()` no-op stub
- ✅ `serve.py` fallback 改为返回"前端未构建"提示页（不再调 `build_gallery_html`）
- ✅ `gallery_cmd.py` 改为打印 deprecation 提示（"Use xdl serve <db>"）
- ✅ `pyproject.toml` package-data 移除 `static/*`，保留 `static/dist/*`

**O30: `xdl vacuum <db>` 命令**
- ✅ `store.py` 加 `vacuum()` 方法：close_all → wal_checkpoint(TRUNCATE) → VACUUM → ANALYZE → 清理空 -wal/-shm，返回 before/after/reclaimed 字节数（含 WAL 侧车文件）
- ✅ `xdl/commands/vacuum.py` 新命令：支持 `--analyze-only` 跳过 VACUUM
- ✅ `cli.py` 注册 `vacuum` 命令

**验证：** serve.py 正确返回 Vue SPA HTML + JS/CSS 静态资源；vacuum 功能测试通过（删除 10/20 项后 VACUUM 回收空间、数据完整性保持）；`--analyze-only` 通过；`gallery` 命令显示 deprecation 提示；16 个 CLI 命令全部注册。

### 2026-06-23 (续) — vacuum 改进 + O23 + O29

**vacuum 命令改进：扫描→报告→确认→执行**
- ✅ `store.py` 加 `estimate_reclaimable()` 方法（`PRAGMA freelist_count`/`page_count`）
- ✅ `store.py` 加 `checkpoint_wal()` 轻量 WAL 合并方法
- ✅ vacuum 命令改为 4 阶段：扫描（带状态）→ 报告（Panel + Table）→ 确认 → 执行
- ✅ 碎片率 < 1% 时阻止 VACUUM，建议快速 WAL 合并（< 1 秒）代替
- ✅ 显示预估 VACUUM 耗时（~20s/GB）
- ✅ 新增 `--force` 选项强制 VACUUM、`-y/--yes` 跳过确认
- ✅ 扫描 + 执行阶段均有 step-by-step 状态提示（`status.update`）

**O23: WAL checkpoint**
- ✅ `store.py` `close_all()` 时不再特别 checkpoint（但 vacuum 命令会 TRUNCATE checkpoint）
- ✅ 新增 `checkpoint_wal()` 方法供 vacuum 低碎片路径使用

**O29: `animated_gif` 统一最高码率**
- ✅ `media_parser.py` `animated_gif` 和 `video` 都选最高 bitrate variant

### 2026-06-23 (续) — N17 重复图片检测

详细计划见 `docs/plans/2026-06-23-N17-duplicate-detection.md`。

**任务 1: `xdl/phash.py` + store 方法**
- ✅ `xdl/phash.py` 新建：`compute_sha256`、`compute_dhash`（Pillow 9×8 灰度）、`hamming_distance`、`_UnionFind`
- ✅ `store.py` schema 迁移：`media.sha256` + `media.dhash` 列 + 索引
- ✅ `store.py` 新增：`compute_hashes`、`count_missing_hashes`、`find_exact_duplicates`、`find_near_duplicates`（分桶 + union-find）、`get_duplicate_stats`、`update_media_hashes`、`get_media_id`
- ✅ dHash 存储为 SQLite signed 64-bit（unsigned → signed 转换）

**任务 2: `xdl dedupe` CLI 命令**
- ✅ `xdl/commands/dedupe.py` 新建：扫描哈希（Rich Progress）→ 分析重复 → 统计报告 → 逐组详情展示
- ✅ 选项：`--scan-only`、`--exact`、`--near`、`--threshold`、`--delete`、`--yes`、`--dry-run`
- ✅ `cli.py` 注册 `dedupe` 命令

**任务 3: 下载时自动计算哈希**
- ✅ `downloader.py` `download_one` 保存 media 后自动计算 SHA-256（同步，极快）+ dHash（`asyncio.to_thread`，Pillow ~1ms）
- ✅ `store.py` `update_media_hashes` + `get_media_id` 支持增量更新

**任务 4: serve API + Vue 去重页面**
- ✅ `serve.py` 新增 `/api/dedupe/stats`、`/api/dedupe/exact`、`/api/dedupe/near`、`DELETE /api/dedupe`（批量删除）
- ✅ API 返回 `display`（display_name）字段
- ✅ `DedupePage.vue` 新建：选择模式 + 阈值 → 点击「开始分析」→ 逐组展示缩略图 + ✓/✗ 切换 → 批量删除
- ✅ 默认保留逻辑：大小一致选最早的，大小不一致选最大的
- ✅ 点击用户名称弹出用户详情弹窗（预览缩略图 + 跳转用户页）
- ✅ 复用 Lightbox（查看大图）、缩略图端点
- ✅ `router.js` 注册 `/#/dedupe` 路由
- ✅ TopBar 新增「去重」按钮入口
- ✅ `stores/gallery.js` 新增去重状态和 actions

**验证：** 全模块导入 OK；17 个 CLI 命令注册；store 功能测试通过（compute_hashes/find_exact/find_near/batch delete）；serve API 测试通过；downloader 自动哈希测试通过；CLI `--delete --yes` 端到端测试通过。

### 2026-06-23 (续) — 搜索结果 + 前端修复

- ✅ 高级搜索结果缩略图从 `120px` 改为 `200px`（`style.css` `#search-results .media-grid`）
- ✅ `store.js` 修复 `dedupeMode` 未声明导致的前端崩溃
- ✅ DedupePage 改为手动开始分析（不自动查询）
- ✅ DedupePage 默认保留逻辑：大小一致→最早，大小不一致→最大

### 2026-06-25 — O18 + O26 + O27

**O18: `scanned` 计数语义模糊**
- ✅ `_feed.py` 新增 `with_media` 计数器，只有真正抽出媒体的推文才累加
- ✅ 状态行改为 `{scanned} scanned · {with_media} w/ media | {photos} photos | …`
- ✅ `_helpers.py` `_print_summary` 新增 `with_media` 参数，summary 同时显示扫描推文数与有媒体推文数

**O26: 无 schema 版本管理**
- ✅ `store.py` 新增 `_SCHEMA_VERSION = 3` 类常量
- ✅ `_setup()` 改为版本化迁移：v1 基础表 → v2 `media.sha256`/`dhash` → v3 `image_embeddings.dim`
- ✅ 从 `settings.schema_version` 读取当前版本，缺失时自动检测并补齐
- ✅ 新 DB 在 CREATE TABLE 中即包含全部字段；老 DB 通过 `ALTER TABLE ADD COLUMN` + 索引创建补齐
- ✅ 列依赖的索引（`idx_media_sha256`/`idx_media_dhash`/`idx_emb_dim`）移入对应版本迁移，避免老 DB 索引创建引用不存在的列

**O27: `image_embeddings` 无维度元数据**
- ✅ `image_embeddings` 表新增 `dim INTEGER` 列（v3 迁移）
- ✅ `save_embedding()` 自动记录 `dim = len(embedding) // 4`，并可选写入 `settings.clip_model`
- ✅ `get_all_embeddings_with_meta(dim=...)` 支持按维度过滤，防止矩阵形状不匹配
- ✅ 新增 `get_embedding_dim_stats()` 返回 `{dim: count}` 维度分布
- ✅ `downloader.py` 与 `compute_missing_embeddings()` 保存向量时同时记录 dim/model
- ✅ `serve.py` 文搜图/以图搜图在矩阵运算前校验查询向量维度，维度不匹配时返回 404 + 维度统计
- ✅ `clip_encoder.py` `_MODEL_NAME` 改为公开常量 `MODEL_NAME`

**验证：** 全模块导入 OK；CLI `--help` 正常；新 DB `schema_version=3` 且 `dim`/`sha256`/`dhash` 列均存在；模拟 v1（无 hashes/dim）和 v2（有 hashes、无 dim）老 DB 迁移到 v3 成功，旧 embedding 的 dim 自动回填（`LENGTH(embedding)/4`）；按维度过滤 embedding 查询测试通过（dim=3 仅返回 3 维向量，dim=5 仅返回 5 维向量）。

### 2026-06-25 (续) — N24: sqlite-vec 向量索引优化

**目标：** 用 sqlite-vec 的 `vec0` 虚拟表替代全量加载 + numpy 暴力矩阵乘，显著降低大库搜索时的 I/O 与内存。

- ✅ `pyproject.toml` 添加 `sqlite-vec>=0.1.0` 依赖
- ✅ `store.py` 连接创建时自动加载 sqlite-vec 扩展；无扩展时优雅降级到原有 numpy 路径
- ✅ `store.py` 新增 `vec_embeddings` vec0 虚拟表（`distance_metric=cosine`），以 `media.id` 作为 rowid
- ✅ `save_embedding()` 同步写入 `image_embeddings` 与 `vec_embeddings`；更新时先 DELETE 再 INSERT（vec0 不支持 `INSERT OR REPLACE`）
- ✅ `compute_missing_embeddings()` 批量计算时也回填 vec0 索引
- ✅ `delete_media()` / `delete_user()` 同步删除 vec0 中对应向量
- ✅ `store.py` 新增 `search_similar(query_vec, limit)`：用 `WHERE embedding MATCH ? AND k = ?` 走 SQLite 内部 KNN
- ✅ `serve.py` 文搜图/以图搜图统一调用 `_run_vector_search()`：优先 sqlite-vec，失败时回退 numpy；结果构建逻辑复用 `_build_search_items()`
- ✅ 搜索结果与 numpy 回退结果 rank 完全一致，分数仅四舍五入差异

**验证：** 新 DB 保存 embedding 后 `vec_embeddings` 自动创建并含对应行；老 DB（只有 `image_embeddings`）打开时自动建 vec0 表并回填；删除 media/user 后 vec0 同步清理；`sqlite-vec` 不可用时自动走 numpy 路径；`VACUUM` 对含 vec0 的 DB 正常执行。
