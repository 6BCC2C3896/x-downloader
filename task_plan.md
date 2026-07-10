# xdl 后续更新计划

## 目标

将 xdl 从当前实验性分支状态整理为可发布、可维护的 0.3.0 版本。核心原则：先解决安装体验和工程基础，再优化代码结构，最后补齐文档和功能体验。

---

## 阶段一：工程基础（最高优先级）

### 1.1 依赖分层

- 将 `sentence-transformers` 和 `sqlite-vec` 从硬依赖改为 `project.optional-dependencies` 的 `ai` 扩展
- 验证 `pip install -e .` 不再拉取 PyTorch
- 同步 `requirements.txt` 或废弃，并更新安装说明
- 确保代码在缺少 AI 依赖时仍能优雅降级（已有 `sqlite-vec` 检查，需补 `clip_encoder` 的 try/except 保护）

### 1.2 搭建测试与 CI

- 添加 `pytest` 测试目录，覆盖关键路径：
  - `media_parser`：photo / video / gif / 转推 / 引用推文解析
  - `client._parse_timeline`：TimelineTimelineItem / TimelineTimelineModule / TimelineAddToModule 分页
  - `phash`：dHash / 汉明距离 / 去重组
  - `store`：schema 迁移 v0 → v3、触发器、聚合缓存回填
  - `downloader`：并发下载、.part 原子写入、重试
- 添加 GitHub Actions：ruff lint、pytest
- 删除并替换仓库中的 scratch 文件：`_t_fav.js`、`_t_thumbs.py`、`_test_merge.py`、`_test_merge2.py`

### 1.3 仓库清理

- 修复 `.gitignore` 中重复的 `!xdl/static/dist/` 条目
- 更新 `pyproject.toml` 中的 GitHub URL 占位符（`yourusername/x-downloader`）
- 将版本号从 `0.2.0` 升至 `0.3.0`，并同步 `__init__.py`

---

## 阶段二：文档对齐

- 更新 `README.md`：
  - 补充 AI 语义搜索、去重、导出、vacuum、import-folder、merge-db、compute-embeddings 功能表
  - 更新项目结构（新增 `frontend/`、`clip_encoder.py`、`phash.py` 等）
  - 修正存储模式表（folder 模式已不再支持通过 `xdl serve` 浏览）
- 更新 `AGENTS.md` 模块表，补全 6 个新增命令和 2 个新增模块
- 更新 `CHANGELOG.md` 的 `[Unreleased]`，补全 Vue 前端、任务执行、CLIP 搜索、去重等条目

---

## 阶段三：代码质量

### 3.1 热路径性能修复

- 将 `download_one` 中每次调用 `_validated_config()` 改为从 `download_all` 传入 `vector_mode` 参数
- 将 `client.py` 中函数内 `import random as _random` 提到模块顶部

### 3.2 错误可见性

- 将 `downloader.py` 中 `except Exception: pass` 改为 `console.print(...)` 或 `logger.warning(...)` 输出
- 对 hash 计算和 embedding 生成失败提供至少 warning 级别日志

### 3.3 大文件拆分（可选，有测试覆盖后更安全）

- `serve.py` 拆分为路由分发 + `api/users.py`、`api/media.py`、`api/search.py`、`api/tasks.py`
- `store.py` 拆分为 `store.py` + `migrations.py` + `vector.py`

---

## 阶段四：功能体验

### 4.1 语义搜索

- 首次使用 AI 搜索时自动提示安装 `xdl[ai]`
- 利用已有的 SSE 任务基础设施，提供 embedding 计算进度
- 完善前端 SearchPage，支持文本搜索和以图搜图的引导

### 4.2 去重工作流

- 完善 `DedupePage.vue`，提供预览和批量删除/保留交互
- 在去重结果中标记“最佳保留项”（如最高分辨率、最早发布）

### 4.3 发布准备（可选）

- 配置 `pyproject.toml` 的 classifiers 和 keywords
- 添加 `python -m build` 和自动发布 workflow
- 在 GitHub 创建 v0.3.0 Release

---

## 验收标准

1. `pip install -e .` 在 30 秒内完成且不安装 PyTorch
2. `pip install -e ".[ai]"` 成功启用语义搜索和去重
3. `pytest` 至少覆盖 media_parser、client._parse_timeline、phash、store 迁移
4. GitHub Actions 的 ruff 和 pytest 通过
5. README 和 AGENTS.md 准确描述当前所有功能
6. 无已跟踪的 scratch 文件

---

## 状态跟踪

- 阶段 1.1：未开始
- 阶段 1.2：未开始
- 阶段 1.3：未开始
- 阶段 2：未开始
- 阶段 3.1：未开始
- 阶段 3.2：未开始
- 阶段 3.3：未开始
- 阶段 4：未开始
