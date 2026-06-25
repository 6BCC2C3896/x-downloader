# N10 瀑布流 + N19 主题切换 实施计划

> 生成于 2026-06-26。N10 和 N19 共享配置存储机制，合并实施。

## 目标

- **N10**：媒体网格支持「正方形网格」（当前）与「瀑布流」两种布局，用户可切换，偏好持久化到 DB
- **N19**：支持「暗色」（当前）与「亮色」主题切换，偏好持久化到 DB

## 配置存储

两功能复用已有的 `settings` 表（`key TEXT PRIMARY KEY, value TEXT`）：

| key | 可选值 | 默认 |
|-----|--------|------|
| `gallery_layout` | `grid` / `masonry` | `grid` |
| `theme` | `dark` / `light` | `dark` |

### 后端 API

新增一个统一的设置端点，避免每加一个配置就加一个路由：

```
GET  /api/settings          → {"layout":"grid","theme":"dark"}
PUT  /api/settings          ← {"layout":"masonry"}  （部分更新）
```

- `GET` 一次返回所有画廊设置，前端初始化时调用
- `PUT` 接受部分 JSON，只更新传入的字段，未传入的保持不变
- 后端用 `store.get(key)` / `store.set(key, value)` 读写 `settings` 表

### 改动文件

| 文件 | 改动 |
|------|------|
| `xdl/serve.py` | `do_GET` 加 `/api/settings` 路由 → `_serve_api_settings()`；`do_PUT` 加 `/api/settings` 路由 → `_serve_api_put_settings()` |

---

## N10 瀑布流

### 方案：CSS `columns` 纯 CSS 瀑布流

不需要宽高元数据、不需要 JS 计算布局。图片保持自然宽高比，浏览器按列排列。

**为什么不选 JS masonry（如 vue-virtual-masonry）：**
- 当前 `loading="lazy"` + `MediaGrid.vue` 已有数千项的渲染基础
- CSS `columns` 零依赖、零计算、浏览器原生支持
- 列序是纵向填充（第一列填满再第二列），对媒体浏览场景可接受（Pinterest 同理）
- 后续如果需要横向列序，可再引入 JS 方案

### CSS 实现

在 `style.css` 新增：

```css
/* ── Masonry layout ── */
.media-grid.masonry {
    display: block;                /* 覆盖 grid */
    columns: 5;
    column-gap: 3px;
}
.media-grid.masonry .media-item {
    break-inside: avoid;
    aspect-ratio: auto;            /* 覆盖正方形 */
    margin-bottom: 3px;
    height: auto;                  /* 图片自然高度 */
}
.media-grid.masonry .media-item img,
.media-grid.masonry .media-item video {
    width: 100%;
    height: auto;                  /* 保持原始比例 */
    object-fit: cover;             /* 防止 1px 间隙 */
}

/* 响应式列数 */
@media (max-width: 1200px) { .media-grid.masonry { columns: 4; } }
@media (max-width: 768px)  { .media-grid.masonry { columns: 3; } }
@media (max-width: 480px)  { .media-grid.masonry { columns: 2; } }
```

### 切换按钮

在 `UserDetail.vue` 的 `.filter-tabs` 区域，现有「全部/图片/视频」筛选器旁边，加一个布局切换按钮组：

```
全部 | 图片 | 视频  |  默认 最新 最早  |  ▦ 网格 ☰ 瀑布  |  多选
```

两个按钮用 `store.layout` 的值决定 active 状态。

### 改动文件

| 文件 | 改动 |
|------|------|
| `frontend/src/assets/style.css` | 新增 `.media-grid.masonry` 相关样式 |
| `frontend/src/stores/gallery.js` | 新增 `layout` ref + `setLayout()` action |
| `frontend/src/components/MediaGrid.vue` | `<div class="media-grid" :class="{ masonry: store.layout === 'masonry' }">` |
| `frontend/src/components/UserDetail.vue` | `.filter-tabs` 内加布局切换按钮 |
| `frontend/src/components/SearchPage.vue` | 搜索结果同样支持 masonry（复用 store.layout） |

### 注意事项

- 搜索结果网格 `#search-results .media-grid` 当前有独立的 `grid-template-columns` 覆盖（`style.css:269`），masonry 模式下需同样覆盖为 `columns`
- 收藏夹页面如果也用 `MediaGrid`，自动继承布局设置
- skeleton loading（`UserDetail.vue:37`）保持 grid，不切换（加载中无需瀑布流）

---

## N19 主题切换

### 方案：CSS 变量 + `data-theme` 属性

将 `style.css` 中所有硬编码颜色提取为 `:root` CSS 变量，`body[data-theme="light"]` 覆盖变量值。切换时只需改 `body` 的 `data-theme` 属性，全站即时生效。

### CSS 变量清单

从当前 `style.css` 提取 ~14 个变量：

```css
:root {
    /* 背景 */
    --bg: #000;
    --bg-card: #0A0A0A;
    --bg-elevated: #0E0E0E;
    --bg-input: #050505;

    /* 文字 */
    --fg: #E8E0D0;
    --fg-muted: #A89880;
    --fg-faint: #7A7164;
    --fg-disabled: #6B5E50;

    /* 边框 */
    --border: #2A2520;
    --border-light: #1A1815;
    --border-hover: #3D3529;

    /* 强调色 */
    --accent: #C9A84C;
    --accent-dark: #8B6914;
    --accent-bg: rgba(201,168,76,.08);

    /* 危险色 */
    --danger: #C43535;
}

body[data-theme="light"] {
    --bg: #F5F2EC;
    --bg-card: #FFFFFF;
    --bg-elevated: #FAFAF8;
    --bg-input: #FFFFFF;

    --fg: #1A1815;
    --fg-muted: #5A5048;
    --fg-faint: #8A7E70;
    --fg-disabled: #B0A898;

    --border: #D5CFC4;
    --border-light: #E5E0D8;
    --border-hover: #C9A84C;

    --accent: #8B6914;
    --accent-dark: #6B5210;
    --accent-bg: rgba(139,105,20,.08);

    --danger: #C43535;
}
```

### 替换工作量

`style.css` 共 280 行，约 50+ 处硬编码颜色。逐段替换：

| 原值 | 替换为 |
|------|--------|
| `background:#000` | `background:var(--bg)` |
| `color:#E8E0D0` | `color:var(--fg)` |
| `border-color:#2A2520` | `border-color:var(--border)` |
| `#C9A84C` | `var(--accent)` |
| `#0A0A0A`（卡片背景） | `var(--bg-card)` |
| `#7A7164`（次要文字） | `var(--fg-faint)` |
| `#1A1815`（浅边框） | `var(--border-light)` |
| `rgba(201,168,76,.08)` | `var(--accent-bg)` |
| `#C43535` | `var(--danger)` |
| ... | ... |

### 切换按钮

在 `TopBar.vue` 右侧（「更新」按钮旁）加一个主题切换按钮：

```html
<button class="ft" @click="store.toggleTheme()" title="切换主题">
  {{ store.theme === 'dark' ? '☀' : '☾' }}
</button>
```

### 前端状态

`stores/gallery.js`：

```js
const theme = ref('dark')
const layout = ref('grid')

function applyTheme() {
    document.body.setAttribute('data-theme', theme.value)
}

function toggleTheme() {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
    applyTheme()
    saveSettings()
}

function setLayout(l) {
    layout.value = l
    saveSettings()
}

async function loadSettings() {
    try {
        const res = await fetch('/api/settings')
        const data = await res.json()
        if (data.theme) { theme.value = data.theme; applyTheme() }
        if (data.layout) layout.value = data.layout
    } catch {}
}

async function saveSettings() {
    fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ theme: theme.value, layout: layout.value }),
    })
}
```

在 `init()` 中调用 `loadSettings()`，确保页面加载时即应用主题（避免暗→亮闪烁）。

### 防闪烁

`App.vue` 的 `onMounted` 中 `store.init()` 是异步的，如果默认暗色但用户偏好亮色，会先闪一下暗色再变亮。解决方案：

在 `index.html` 的 `<head>` 中加一段内联脚本，在 Vue 加载前从 `localStorage` 读取主题并设置 `data-theme`：

```html
<script>
  // 防主题闪烁：Vue 加载前先应用上次主题
  try {
    const t = JSON.parse(localStorage.getItem('xdl_settings') || '{}').theme || 'dark'
    document.body.setAttribute('data-theme', t)
  } catch { document.body.setAttribute('data-theme', 'dark') }
</script>
```

同时前端在 `saveSettings()` 时也写一份到 `localStorage`，供下次加载时读取。DB 是持久存储，localStorage 是防闪烁缓存。

### 改动文件

| 文件 | 改动 |
|------|------|
| `frontend/src/assets/style.css` | 提取 CSS 变量 + `body[data-theme="light"]` 覆盖 + 全文替换硬编码色值 |
| `frontend/src/stores/gallery.js` | 新增 `theme`/`layout` ref + `toggleTheme()`/`setLayout()` + `loadSettings()`/`saveSettings()` |
| `frontend/src/components/TopBar.vue` | 加主题切换按钮 |
| `frontend/src/components/UserDetail.vue` | 加布局切换按钮组 |
| `frontend/src/components/MediaGrid.vue` | 绑定 masonry class |
| `frontend/index.html`（或 `frontend/src/index.html`） | 加防闪烁内联脚本 |
| `frontend/src/App.vue` | `onMounted` 中调 `loadSettings()`（或在 `init()` 内） |

---

## 后端改动

### `xdl/serve.py`

`do_GET` 路由表加一行：
```python
elif path == "/api/settings":
    self._serve_api_settings(head_only)
```

`do_PUT` 路由表加一行：
```python
elif path == "/api/settings":
    self._serve_api_put_settings()
```

新增两个方法：

```python
def _serve_api_settings(self, head_only=False):
    store = self.__class__.store
    data = {
        "layout": store.get("gallery_layout") or "grid",
        "theme": store.get("theme") or "dark",
    }
    body = _json.dumps(data, separators=(",", ":")).encode("utf-8")
    self._send_json(body, head_only=head_only)

def _serve_api_put_settings(self):
    store = self.__class__.store
    length = int(self.headers.get("Content-Length", 0))
    body = self.rfile.read(length) if length else b"{}"
    try:
        data = _json.loads(body)
    except Exception:
        self._send(400, "application/json", b'{"error":"bad json"}')
        return
    if "layout" in data and data["layout"] in ("grid", "masonry"):
        store.set("gallery_layout", data["layout"])
    if "theme" in data and data["theme"] in ("dark", "light"):
        store.set("theme", data["theme"])
    self._send(200, "application/json", b'{"ok":true}')
```

### 无需改动 `store.py`

`settings` 表已有 `get(key)` / `set(key, value)` 方法，直接复用。

---

## 构建步骤

前端改完后需重新构建，产物写入 `xdl/static/dist/`：

```bash
cd frontend
npm install   # 首次
npm run build # 产物自动输出到 ../xdl/static/dist/
```

`dist/` 已纳入 git（O28），构建后直接提交。

---

## 验证清单

- [ ] `GET /api/settings` 返回 `{"layout":"grid","theme":"dark"}`
- [ ] `PUT /api/settings` `{"layout":"masonry"}` 后 `GET` 返回更新值
- [ ] 切换布局后媒体网格从正方形变瀑布流，图片保持原始比例
- [ ] 切换主题后全站颜色即时变化，无残留硬编码色
- [ ] 刷新页面后布局/主题保持（从 DB 读取）
- [ ] 防闪烁脚本生效（亮色用户刷新时不闪暗色）
- [ ] 响应式：手机端瀑布流 2 列，桌面端 5 列
- [ ] 搜索结果页也支持布局切换
- [ ] `xdl serve` 关闭再重开，设置持久化
