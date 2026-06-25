# N17 — 重复图片检测 实施计划

> 生成于 2026-06-23。基于对 `xdl/store.py` schema、`xdl/thumb.py`（Pillow）、`xdl/clip_encoder.py`（CLIP 向量）的审计。

## 目标

检测数据库中视觉相同或高度相似的图片，让用户审查并批量删除重复项，回收存储空间。

## 两层检测策略

重复检测有两种不同的"重复"语义，需要分两层处理：

### 第一层：精确重复（SHA-256 内容哈希）

两张图片**字节完全相同**（同一文件被多次下载，如同一推文被转推、同一图片被多个用户分享）。

- **方法**：对 `media.data` BLOB 计算 SHA-256，存入新列 `media.sha256`
- **优点**：100% 精确、计算快（~200 MB/s）、零误报
- **缺点**：只能检测字节级相同，不能检测"视觉相同但编码不同"（如 JPEG 质量差异、尺寸缩放）
- **成本**：需全表扫描一次计算哈希（6.7 GB / 10k 张 ≈ 30 秒），之后增量计算

### 第二层：感知重复（dHash 感知哈希）

两张图片**视觉相同或高度相似**（同一图片不同分辨率、轻度裁剪、水印差异）。

- **方法**：用 Pillow 将图片缩放到 9×8 灰度，计算 dHash（64 bit），存入新列 `media.dhash`；汉明距离 ≤ 阈值（默认 5）即视为重复
- **优点**：能检测视觉相似、计算快（Pillow 缩放 ~1ms/张）、dHash 对缩放/压缩鲁棒
- **缺点**：有少量误报（需人工确认）、对大角度旋转/裁剪不敏感
- **成本**：需全表扫描解码每张图片（10k 张 ≈ 15 秒），之后增量计算
- **依赖**：仅 Pillow（已是项目依赖），无需 `imagehash` 第三方库

### 为什么不用 CLIP 向量？

CLIP 向量（已有 `image_embeddings` 表）理论上也能做相似度检测，但：

1. **精度不匹配** — CLIP 是语义相似（"两只猫" → 相似），不是像素相似（同一张猫图的不同裁剪 → CLIP 可能差异更大）
2. **覆盖不全** — 只有不开启 `vector_mode` 时才有向量，且视频没有向量
3. **计算成本高** — CLIP 编码 ~200ms/张，dHash ~1ms/张
4. **维度过高** — 1024 维向量做全 pairwise 比较是 O(N²×1024)，dHash 是 O(N²×64) 且可用哈希桶加速

CLIP 向量适合做"以图搜图"（已有功能），不适合做"精确去重"。

## 不用 CLIP，用 dHash + SHA-256 的理由

| 维度 | SHA-256 | dHash | CLIP 向量 |
|---|---|---|---|
| 检测类型 | 字节级完全相同 | 视觉相似 | 语义相似 |
| 精度 | 100% 精确 | 高（少量误报） | 中（语义≠像素） |
| 计算速度 | ~200 MB/s | ~1000 张/秒 | ~5 张/秒 |
| 依赖 | 标准库 | Pillow（已有） | sentence-transformers（重） |
| 覆盖范围 | 全部媒体 | 仅图片 | 仅图片 + 需 vector_mode |
| 适合场景 | 精确去重 | 相似去重 | 以图搜图 |

## 数据库变更

### 新增列

```sql
ALTER TABLE media ADD COLUMN sha256 TEXT;       -- 64 hex chars
ALTER TABLE media ADD COLUMN dhash  INTEGER;    -- 64-bit signed int (unsigned stored as signed)
```

因 SQLite 不支持 `IF NOT EXISTS` 加列，用 Python 检查 `PRAGMA table_info(media)` 后条件执行。

### 新增索引

```sql
CREATE INDEX IF NOT EXISTS idx_media_sha256 ON media(sha256);
CREATE INDEX IF NOT EXISTS idx_media_dhash ON media(dhash);
```

`sha256` 索引让精确去重查询变成 O(1) lookup；`dhash` 索引辅助范围扫描。

## 模块设计

### `xdl/phash.py`（新建）

```python
def compute_sha256(data: bytes) -> str:
    """返回 64 字符 hex SHA-256。"""

def compute_dhash(image_bytes: bytes) -> int | None:
    """计算 dHash 感知哈希（64-bit），返回 unsigned int。无效图片返回 None。
    
    算法：
    1. Pillow 打开 → convert("L") 灰度 → resize(9, 8)
    2. 逐行比较相邻像素：左 > 右 → bit 1，否则 bit 0
    3. 64 bits 组合为一个整数
    """

def hamming_distance(a: int, b: int) -> int:
    """两个 dHash 的汉明距离（不同 bit 数）。"""

def dhash_to_hex(h: int) -> str:
    """dHash → 16 字符 hex 字符串（用于显示）。"""
```

### `SQLiteStore` 新增方法

```python
def compute_hashes(self, progress=None) -> dict:
    """为所有缺少 sha256/dhash 的媒体计算哈希。
    
    全表扫描 media.data，逐行计算：
    - sha256：所有媒体类型（图片 + 视频）
    - dhash：仅 photo 类型（视频无法用 dHash）
    
    每计算 100 行 commit 一次，避免长事务。
    返回 {"computed": int, "skipped": int}。
    """

def find_exact_duplicates(self) -> list[list[dict]]:
    """查找 SHA-256 完全相同的重复组。
    
    SELECT sha256, COUNT(*) FROM media WHERE sha256 IS NOT NULL
    GROUP BY sha256 HAVING COUNT(*) > 1
    
    每组返回 [{id, user_id, filename, tweet_id, sha256, downloaded_at}, ...]
    按组返回，组内按 downloaded_at ASC（最旧的排第一，作为"保留"候选）。
    """

def find_near_duplicates(self, threshold: int = 5) -> list[list[dict]]:
    """查找 dHash 汉明距离 ≤ threshold 的相似组。
    
    策略：将 dhash 按 high-bits 分桶（前 12 bit = 4096 个桶），
    仅在桶内做 pairwise 比较，避免 O(N²) 全比较。
    桶内两两计算 hamming_distance，≤ threshold 的归为一组。
    用 union-find 合并传递性相似对（A~B, B~C → A,B,C 同组）。
    
    每组返回 [{id, user_id, filename, tweet_id, dhash, downloaded_at}, ...]
    """

def get_duplicate_stats(self) -> dict:
    """返回 {"total_media": int, "with_hashes": int, "exact_dup_groups": int,
    "exact_dup_items": int, "near_dup_groups": int, "near_dup_items": int}。"""
```

### `xdl/commands/dedupe.py`（新建）

CLI 命令：`xdl dedupe <db>`

```
xdl dedupe gallery.db                    # 扫描 + 显示报告
xdl dedupe gallery.db --scan-only        # 只计算哈希，不显示重复
xdl dedupe gallery.db --threshold 8      # 调整 dHash 汉明距离阈值
xdl dedupe gallery.db --exact            # 只查精确重复
xdl dedupe gallery.db --near             # 只查感知重复
xdl dedupe gallery.db --delete           # 交互式删除（每组保留最旧的）
xdl dedupe gallery.db --delete --yes     # 非交互式自动删除
xdl dedupe gallery.db --dry-run          # 只显示会删什么，不实际删
```

**流程：**

1. **计算哈希阶段**（带进度条）
   - 全表扫描，为缺少 `sha256`/`dhash` 的行计算
   - Rich Progress 显示 "计算哈希… 3500/10834"
   - 增量计算：已有哈希的行跳过

2. **分析重复阶段**（带状态提示）
   - 精确重复：SQL GROUP BY + HAVING
   - 感知重复：分桶 + pairwise + union-find
   - 显示 "分析重复… 检查 4096 个桶"

3. **报告阶段** — 统计概览

   ```
   ╭ 重复检测结果 — gallery.db ─╮
   │ 媒体总数          10,834        │
   │ 已有哈希          10,834        │
   │ ── 精确重复 ──                  │
   │ 重复组            23            │
   │ 重复文件          67 (可删 44)  │
   │ 可回收空间        125.3 MB      │
   │ ── 感知重复 ──                  │
   │ 重复组            8             │
   │ 重复文件          21 (可删 13)  │
   │ 可回收空间        32.1 MB       │
   ╰────────────────────────────────╯
   ```

4. **重复组详情** — 逐组列出具体是哪些图片

   统计概览之后，逐组展示重复详情。每组包含：
   - 组号 + 类型（精确/感知）+ 相似度
   - 每个成员：文件名、所属用户、推文链接、下载时间、文件大小、**缩略图路径**
   - 默认保留最旧的（标 ✓ KEEP），其余标 ✗ DEL

   **CLI 文本模式**（`xdl dedupe gallery.db --exact`）：

   ```
   ╭─ 精确重复组 1/23  (3 张相同, 可回收 2 张, 4.2 MB) ──╮
   │                                                      │
   │  ✓ KEEP  t123456_00.jpg                              │
   │          @user_a  2024-03-15 14:22  1.4 MB            │
   │          https://x.com/i/status/123456                │
   │          缩略图: /thumb/uid_a/t123456_00.jpg           │
   │                                                      │
   │  ✗ DEL  t789012_00.jpg                               │
   │          @user_b  2024-04-01 09:30  1.4 MB            │
   │          https://x.com/i/status/789012                │
   │          缩略图: /thumb/uid_b/t789012_00.jpg           │
   │                                                      │
   │  ✗ DEL  t345678_00.jpg                               │
   │          @user_c  2024-04-10 18:05  1.4 MB            │
   │          https://x.com/i/status/345678                │
   │          缩略图: /thumb/uid_c/t345678_00.jpg           │
   │                                                      │
   ╰──────────────────────────────────────────────────────╯

   ╭─ 感知重复组 1/8  (汉明距离 2, 可回收 1 张, 850 KB) ──╮
   │                                                      │
   │  ✓ KEEP  t111111_00.jpg   @user_a  1.2 MB             │
   │          缩略图: /thumb/uid_a/t111111_00.jpg           │
   │                                                      │
   │  ✗ DEL  t222222_00.jpg    @user_b  850 KB             │
   │          (与保留项 dHash 汉明距离 = 2)                 │
   │          缩略图: /thumb/uid_b/t222222_00.jpg           │
   │                                                      │
   ╰──────────────────────────────────────────────────────╯
   ```

   **CLI 交互模式**（`xdl dedupe gallery.db --delete`）：

   逐组询问，用户可以看到每张图的信息并决定：

   ```
   ── 精确重复组 1/23 ──────────────────────────────
   
     ✓ KEEP  t123456_00.jpg  @user_a  2024-03-15  1.4 MB
     ✗ DEL  t789012_00.jpg  @user_b  2024-04-01  1.4 MB
     ✗ DEL  t345678_00.jpg  @user_c  2024-04-10  1.4 MB
   
   缩略图可在浏览器中查看:
     http://127.0.0.1:PORT/thumb/uid_a/t123456_00.jpg  (保留)
     http://127.0.0.1:PORT/thumb/uid_b/t789012_00.jpg  (待删)
     http://127.0.0.1:PORT/thumb/uid_c/t345678_00.jpg  (待删)
   
   操作: (d)删除标记项 (s)跳过此组 (k)保留全部 (a)全部删除后续
   ```

   - `d` — 删除标记为 DEL 的项（默认保留最旧的）
   - `s` — 跳过此组，不删任何项
   - `k` — 保留此组全部（都不删）
   - `a` — 删除此组 + 后续所有组的标记项（相当于剩余全部 --yes）

   `--dry-run` 模式只显示以上信息，不实际删除。

5. **画廊可视化模式**（`xdl dedupe gallery.db --serve` 或 `xdl serve <db>` 后访问去重页）

   CLI 文本模式只能显示路径和元数据，看不到图片本身。真正的可视化审查在浏览器中：

   **新增路由**：`xdl serve <db>` 打开后访问 `/#/dedupe`

   **DedupePage.vue 布局**：

   ```
   ┌─────────────────────────────────────────────────┐
   │  去重审查                         [精确] [感知]  │
   │  23 组精确重复 · 8 组感知重复 · 可回收 157 MB    │
   ├─────────────────────────────────────────────────┤
   │                                                 │
   │  ── 精确重复组 1/23 ──  3 张相同  可回收 4.2 MB  │
   │  ┌─────────┐ ┌─────────┐ ┌─────────┐            │
   │  │  ✓ 保留  │ │  ✗ 删除  │ │  ✗ 删除  │            │
   │  │ [缩略图] │ │ [缩略图] │ │ [缩略图] │            │
   │  │@user_a   │ │@user_b   │ │@user_c   │            │
   │  │03-15     │ │04-01     │ │04-10     │            │
   │  │1.4 MB    │ │1.4 MB    │ │1.4 MB    │            │
   │  └─────────┘ └─────────┘ └─────────┘            │
   │  [点击图片打开 lightbox 查看大图]                 │
   │                                                 │
   │  ── 感知重复组 1/8 ──  汉明距离 2  可回收 850 KB │
   │  ┌─────────┐ ┌─────────┐                        │
   │  │  ✓ 保留  │ │  ✗ 删除  │                        │
   │  │ [缩略图] │ │ [缩略图] │                        │
   │  │@user_a   │ │@user_b   │                        │
   │  └─────────┘ └─────────┘                        │
   │                                                 │
   ├─────────────────────────────────────────────────┤
   │  已选 44 项待删 · 可回收 157 MB  [删除选中]      │
   └─────────────────────────────────────────────────┘
   ```

   **交互细节**：
   - 每组内并排显示所有重复项的缩略图（复用 `/thumb/{uid}/{filename}` 端点）
   - 点击任意缩略图 → 打开 lightbox 查看大图（复用现有 Lightbox.vue）
   - 每张图下方显示：用户名、下载日期、文件大小
   - 精确重复组显示"3 张完全相同"
   - 感知重复组显示"汉明距离 = 2"
   - 每张图有 ✓/✗ 切换按钮（默认最旧 = ✓，其余 = ✗）
   - 用户可手动切换保留/删除标记
   - 底部显示已选待删总数 + 可回收空间 + [删除选中] 按钮
   - 删除后复用现有的 Dynamic Island toast（显示删除确认 + 撤销）
   - 每张图下方有"查看推文"链接 → `https://x.com/i/status/{tweet_id}`

### `xdl/serve.py` 新增 API

```
GET /api/dedupe/stats       → 重复统计概览
GET /api/dedupe/exact       → 精确重复组列表（含每组所有成员的 uid/filename/tweet_id/size/date）
GET /api/dedupe/near        → 感知重复组列表（同上 + 汉明距离）
DELETE /api/dedupe          → 批量删除（body: {items: [{user_id, filename}, ...]}）
```

**`/api/dedupe/exact` 返回示例**：

```json
{
  "groups": [
    {
      "type": "exact",
      "size_bytes": 1468006,
      "keep": {"uid": "uid_a", "filename": "t123456_00.jpg", "date": "2024-03-15", "size": 1468006, "tid": "123456"},
      "members": [
        {"uid": "uid_a", "filename": "t123456_00.jpg", "date": "2024-03-15", "size": 1468006, "tid": "123456", "screen": "user_a"},
        {"uid": "uid_b", "filename": "t789012_00.jpg", "date": "2024-04-01", "size": 1468006, "tid": "789012", "screen": "user_b"},
        {"uid": "uid_c", "filename": "t345678_00.jpg", "date": "2024-04-10", "size": 1468006, "tid": "345678", "screen": "user_c"}
      ]
    }
  ],
  "total_groups": 23,
  "total_deletable": 44,
  "total_reclaimable": 125300000
}
```

前端用 `members` 渲染缩略图网格，用 `/thumb/{uid}/{filename}` 加载图片。

### 画廊前端（Vue）

**新增组件**：`frontend/src/components/DedupePage.vue`

- 路由：`/#/dedupe`（在 `router.js` 注册）
- 顶栏新增"去重"按钮入口
- 复用现有组件：`Lightbox.vue`（查看大图）、`Toast.vue`（删除反馈）、`MediaGrid.vue` 的样式
- 复用现有 API：`/thumb/{uid}/{filename}`（缩略图）、`/media/{uid}/{filename}`（大图）、`DELETE /api/media/{uid}/{filename}`（单张删除）
- 新增 store 状态：`dedupeGroups`、`dedupeMode`（exact/near）、`dedupeSelected`

## 实施步骤

### 任务 1：创建 `xdl/phash.py` + store 方法

- `compute_sha256`、`compute_dhash`、`hamming_distance`
- `SQLiteStore.compute_hashes()` — 全表扫描 + 增量计算
- `SQLiteStore.find_exact_duplicates()` — SQL GROUP BY，返回每组所有成员（含 uid/filename/tweet_id/size/date/screen_name）
- `SQLiteStore.find_near_duplicates()` — 分桶 + union-find，返回同上 + 汉明距离
- `SQLiteStore.get_duplicate_stats()` — 统计概览
- schema 迁移：`ALTER TABLE media ADD COLUMN sha256/dhash` + 索引

### 任务 2：创建 `xdl dedupe` CLI 命令

- 计算哈希（Rich Progress 进度条）
- 分析重复（状态提示）
- **统计概览面板**（Panel + Table，显示组数/可删数/可回收空间）
- **逐组详情展示**：每组列出所有成员的文件名、用户、日期、大小、推文链接、缩略图路径
- `--delete` 交互式逐组确认：`(d)删除 (s)跳过 (k)保留全部 (a)全部删除后续`
- `--delete --yes` 非交互式（自动保留最旧的）
- `--delete --dry-run` 只显示会删什么
- `--threshold`、`--exact`、`--near`、`--scan-only`
- 注册到 `cli.py`

### 任务 3：下载时自动计算哈希

在 `downloader.py` 的 `download_one` 中，保存 media 后自动计算 `sha256` + `dhash`（仅 photo）：
- SHA-256：`hashlib.sha256(data).hexdigest()`（极快）
- dHash：`await asyncio.to_thread(compute_dhash, data)`（Pillow，~1ms）
- 存入 `media.sha256` / `media.dhash` 列（需 `store.save` 支持哈希参数或单独 UPDATE）

### 任务 4：serve API + Vue 去重页面

- `/api/dedupe/stats` — 统计概览（组数、可删数、可回收空间）
- `/api/dedupe/exact` — 精确重复组列表（每组含所有成员的 uid/filename/tweet_id/size/date/screen_name）
- `/api/dedupe/near` — 感知重复组列表（同上 + 汉明距离）
- `DELETE /api/dedupe` — 批量删除
- **DedupePage.vue**：
  - 顶部 [精确]/[感知] 切换标签
  - 每组并排渲染缩略图（复用 `/thumb/{uid}/{filename}`）
  - 点击缩略图 → lightbox 大图（复用 `Lightbox.vue`）
  - 每张图下方显示用户名/日期/大小/"查看推文"链接
  - ✓/✗ 切换按钮（默认最旧 = ✓）
  - 底部待删总数 + 可回收空间 + [删除选中]
  - 删除后 Dynamic Island toast + 撤销（复用 `Toast.vue`）
- `router.js` 注册 `/#/dedupe` 路由
- 顶栏新增"去重"入口按钮

## 算法细节

### dHash 计算

```python
from PIL import Image

def compute_dhash(image_bytes: bytes) -> int | None:
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("L").resize((9, 8))
        pixels = list(img.getdata())
        h = 0
        for row in range(8):
            for col in range(8):
                left = pixels[row * 9 + col]
                right = pixels[row * 9 + col + 1]
                h = (h << 1) | (1 if left > right else 0)
        return h
    except Exception:
        return None
```

### 感知重复分桶策略

N=10000 张图片的全 pairwise 比较是 5000 万次 — 太慢。

**分桶加速**：取 dHash 的前 12 bit（0-4095）作为桶 key，仅在桶内做 pairwise。两张相似图片的 dHash 前 12 bit 有较大概率相同（汉明距离 ≤ 5 时前 12 bit 不同的概率 < 30%）。

**漏检补偿**：对每个桶，也检查相邻桶（桶 key ±1），覆盖前 12 bit 有 1 bit 差异的情况。

**合并**：用 union-find 将传递性相似对（A~B, B~C）合并为一组。

### 精确重复查询

```sql
SELECT sha256, COUNT(*) AS cnt
FROM media
WHERE sha256 IS NOT NULL
GROUP BY sha256
HAVING cnt > 1
ORDER BY cnt DESC
```

每组取 `downloaded_at` 最旧的为"保留项"，其余为可删除项。

## 性能预估

| 操作 | 10k 张 | 50k 张 |
|---|---|---|
| 首次计算 SHA-256 | ~30s | ~2.5min |
| 首次计算 dHash | ~15s | ~75s |
| 精确重复查询 | <0.1s | <0.5s |
| 感知重复分析（分桶） | ~1s | ~5s |
| 增量计算（新下载） | ~1ms/张 | ~1ms/张 |

## 边界情况

- **视频**：不计算 dHash（只算 SHA-256），因视频帧提取需 ffmpeg 且帧选择不确定
- **GIF**：按图片处理，取第一帧
- **损坏图片**：`compute_dhash` 返回 None，跳过感知重复检测
- **同一推文多张相同图**（X 偶尔出现）：SHA-256 会标记为精确重复
- **不同用户转推同一图片**：URL 可能不同但字节相同 → SHA-256 检测
- **同一图片不同尺寸**：SHA-256 不同，dHash 相同 → 感知重复检测

## 文件变更清单

| 文件 | 变更 | 用途 |
|---|---|---|
| `xdl/phash.py` | 新建 | SHA-256 + dHash + hamming_distance |
| `xdl/store.py` | 修改 | schema 迁移 + `compute_hashes` + `find_exact/near_duplicates` + `get_duplicate_stats` |
| `xdl/commands/dedupe.py` | 新建 | `xdl dedupe` CLI 命令 |
| `xdl/cli.py` | 修改 | 注册 `dedupe` |
| `xdl/downloader.py` | 修改 | 下载后自动计算哈希 |
| `xdl/serve.py` | 修改 | `/api/dedupe/*` 端点 |
| `frontend/src/components/DedupePage.vue` | 新建 | 去重审查页面 |
| `frontend/src/router.js` | 修改 | 添加 `/dedupe` 路由 |
| `pyproject.toml` | 不变 | 无新依赖（Pillow 已有） |

## 验证

```bash
# 计算哈希
xdl dedupe gallery.db --scan-only

# 查看精确重复（逐组列出具体哪些图片）
xdl dedupe gallery.db --exact

# 查看感知重复（阈值 8，显示汉明距离）
xdl dedupe gallery.db --near --threshold 8

# 交互式删除（逐组确认，可看到缩略图路径）
xdl dedupe gallery.db --delete

# 非交互式删除（保留最旧的）
xdl dedupe gallery.db --delete --yes

# 预览会删什么
xdl dedupe gallery.db --delete --dry-run

# 可视化审查（浏览器中看缩略图 + 大图）
xdl serve gallery.db
# 然后浏览器访问 http://127.0.0.1:PORT/#/dedupe
```
