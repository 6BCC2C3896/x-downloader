# 高级搜索 + Vue 重构 实施计划

> **对于代理执行者：** 必须使用子技能 compose:subagent（推荐）或 compose:execute 逐任务执行此计划。

**目标：** 将画廊前端从 vanilla JS 重构为 Vite + Vue 3 应用，添加高级搜索独立页面、剪切板粘贴搜图、搜索结果定位高亮。

**设计约束：** Vue 版本必须与现有 `gallery.html` 的视觉样式 **像素级一致**。所有 CSS 类名、颜色值、间距、动画、交互行为均来自 `xdl/static/gallery.css`（275行）和 `xdl/static/gallery.js`（2151行）。不得自行发明新样式。

**架构：**
- 前端源码在 `frontend/` 目录，使用 Vite + Vue 3 构建
- 构建产物输出到 `frontend/dist/`，构建后复制到 `xdl/static/dist/`
- 路由使用 Vue Router（hash 模式）
- 保持现有后端 API 端点不变（`serve.py` 中的路由全部保留）
- `serve.py` 优先返回 `dist/index.html`（Vue SPA），若不存在则 fallback 到旧 `gallery.html`

**技术栈：** Vue 3, Vite 5, Vue Router 4, Pinia 2

---

## 文件结构

```
frontend/
├── index.html              # Vite 入口 HTML
├── package.json
├── vite.config.js
├── src/
│   ├── main.js             # Vue app 入口
│   ├── App.vue             # 根组件 + 路由视图
│   ├── router.js           # Vue Router 配置
│   ├── stores/
│   │   └── gallery.js      # Pinia store
│   ├── components/
│   │   ├── TopBar.vue
│   │   ├── UserCards.vue
│   │   ├── UserDetail.vue
│   │   ├── MediaGrid.vue
│   │   ├── Lightbox.vue
│   │   ├── SearchPage.vue
│   │   ├── DownloadPanel.vue
│   │   ├── ScrollToTop.vue
│   │   ├── Toast.vue
│   │   ├── ContextMenu.vue
│   │   ├── SelectionBar.vue
│   │   └── KeyboardHints.vue
│   ├── composables/
│   │   ├── useVirtualScroll.js
│   │   ├── useClipboard.js
│   │   ├── useFavorites.js
│   │   └── useKeyboard.js
│   └── assets/
│       └── style.css       # 全局样式（从 gallery.css 迁移，原样保留）
├── public/                 # 静态资源（favicon 等）
└── dist/                   # 构建产物 → 复制到 xdl/static/dist/
```

---

## 任务 1：初始化 Vite + Vue 项目

**文件：**
- 新建：`frontend/package.json`
- 新建：`frontend/vite.config.js`
- 新建：`frontend/index.html`
- 新建：`frontend/src/main.js`
- 新建：`frontend/src/App.vue`
- 新建：`frontend/src/assets/style.css`

- [ ] **步骤 1：创建 `frontend/package.json`**

```json
{
  "name": "x-gallery",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "vue": "^3.4.0",
    "vue-router": "^4.3.0",
    "pinia": "^2.1.0"
  },
  "devDependencies": {
    "@vitejs/plugin-vue": "^5.0.0",
    "vite": "^5.4.0"
  }
}
```

- [ ] **步骤 2：创建 `frontend/vite.config.js`**

```javascript
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8080',
      '/media': 'http://127.0.0.1:8080',
      '/thumb': 'http://127.0.0.1:8080',
    },
  },
})
```

- [ ] **步骤 3：创建 `frontend/index.html`**

从 `gallery.html` 的 `<head>` 复制 meta 标签和字体引用：

```html
<!DOCTYPE html>
<html lang="zh">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#000000">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <title>X Gallery</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
</head>
<body>
  <div id="app"></div>
  <script type="module" src="/src/main.js"></script>
</body>
</html>
```

- [ ] **步骤 4：创建 `frontend/src/assets/style.css`**

**直接复制 `xdl/static/gallery.css` 的全部 275 行内容**，不做任何修改。此文件是视觉一致性的基础。

- [ ] **步骤 5：创建 `frontend/src/main.js`**

```javascript
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './assets/style.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')
```

- [ ] **步骤 6：创建 `frontend/src/App.vue`**

```vue
<template>
  <PageLoading v-if="loading" />
  <TopBar />
  <router-view />
  <ScrollToTop />
  <Toast />
  <ContextMenu />
  <KeyboardHints />
</template>

<script setup>
import { ref, onMounted } from 'vue'
import TopBar from './components/TopBar.vue'
import ScrollToTop from './components/ScrollToTop.vue'
import Toast from './components/Toast.vue'
import ContextMenu from './components/ContextMenu.vue'
import KeyboardHints from './components/KeyboardHints.vue'
import PageLoading from './components/PageLoading.vue'

const loading = ref(true)
onMounted(() => {
  setTimeout(() => { loading.value = false }, 300)
})
</script>
```

- [ ] **步骤 7：验证**

```bash
cd frontend && npm install && npm run dev
# 浏览器访问，确认页面显示黑色背景 + 空白布局（组件尚未填充内容）
```

---

## 任务 2：创建路由和状态管理

**文件：**
- 新建：`frontend/src/router.js`
- 新建：`frontend/src/stores/gallery.js`

- [ ] **步骤 1：创建路由**

路由结构对应 `gallery.html` 中的视图切换逻辑（`showCards` / `showUser` / `showFavorites` / `openSearch`）：

```javascript
import { createRouter, createWebHashHistory } from 'vue-router'
import UserCards from './components/UserCards.vue'
import UserDetail from './components/UserDetail.vue'
import SearchPage from './components/SearchPage.vue'

const routes = [
  { path: '/', name: 'home', component: UserCards },
  { path: '/user/:uid', name: 'user', component: UserDetail, props: true },
  { path: '/user/:uid/:filename', name: 'user-highlight', component: UserDetail, props: true },
  { path: '/favorites', name: 'favorites', component: UserDetail, props: { favMode: true } },
  { path: '/search', name: 'search', component: SearchPage },
]

export default createRouter({
  history: createWebHashHistory(),
  routes,
})
```

- [ ] **步骤 2：创建 Pinia store — `stores/gallery.js`**

状态映射自 `gallery.js` 中的全局变量：

```javascript
// 状态映射自 gallery.js 全局变量
// USERS → users[]
// currentUser → currentUser
// lbFiles/lbIdx → lightbox { files, index, open }
// _favCache → favorites {}
// _favLayout → favLayout ('flat' | 'grouped')
// _API_MODE → 由 serve.py 注入的 CONFIG 对象提供
```

核心 state 字段：
```javascript
{
  // 用户列表
  users: [],            // 原 USERS[]
  totalUsers: 0,        // 分页总数
  usersOffset: 0,       // 当前分页偏移
  usersLimit: 50,       // 每页数量
  userSort: 'name',     // 'name' | 'count' | 'recent'
  userQuery: '',        // 用户搜索关键词
  loadingUsers: false,

  // 用户媒体
  currentUser: null,    // 当前选中用户对象
  currentMedia: [],     // 当前用户媒体列表
  mediaTotal: 0,
  mediaOffset: 0,
  mediaFilter: 'all',   // 'all' | 'image' | 'video'
  mediaSort: 'default', // 'default' | 'desc' | 'asc'
  loadingMedia: false,

  // Lightbox
  lightbox: { open: false, files: [], index: 0 },

  // 收藏夹
  favorites: {},        // 原 _favCache
  favLayout: 'flat',    // 'flat' | 'grouped'
  favView: false,

  // 多选
  selMode: false,
  selected: new Set(),

  // 搜索
  searchOpen: false,
  searchTab: 'text',    // 'text' | 'image'
  searchResults: [],
  searchLoading: false,
  modelReady: false,

  // 下载面板
  dlOpen: false,
  dlCmd: 'user',
  dlRunning: false,
  dlExitCode: null,
  dlLog: [],

  // Toast
  toast: { show: false, type: 'pill', data: null },
}
```

actions 映射自 `gallery.js` 中的函数：
```javascript
// loadUsers(offset, limit, sort, query) → 原 _initApi 中的 fetch('/api/users?...')
// loadMedia(uid, offset, limit, type, order) → 原 showUser 中的 fetch('/api/media/...')
// loadMediaMeta(uid) → 原 fetch('/api/media-meta/...')
// search(q) → 原 onSearchInput → fetch('/api/search?q=...')
// searchImage(file) → 原 _searchByImage → POST /api/search-image
// warmupModel() → 原 _warmupModel → fetch('/api/warmup-model')
// loadFavorites() → 原 _initApi 中的 fetch('/api/favorites')
// saveFavorites() → 原 _favSave → PUT /api/favorites
// toggleFav(uid, item) → 原 _toggleFav
// dlStart(cmd, args) → 原 dlStart → POST /api/task/start
// dlConnectStream() → 原 _dlConnectStream → EventSource('/api/task/stream')
```

- [ ] **步骤 3：验证**

```bash
cd frontend && npm run dev
# 在浏览器控制台调用 store.loadUsers(0, 50, 'name', '') 验证 API 调用
```

---

## 任务 3：迁移全局组件

**文件：**
- 新建：`frontend/src/components/PageLoading.vue`
- 新建：`frontend/src/components/TopBar.vue`
- 新建：`frontend/src/components/ScrollToTop.vue`
- 新建：`frontend/src/components/Toast.vue`
- 新建：`frontend/src/components/ContextMenu.vue`
- 新建：`frontend/src/components/KeyboardHints.vue`
- 新建：`frontend/src/components/SelectionBar.vue`
- 新建：`frontend/src/composables/useKeyboard.js`

**重要：每个组件的 HTML 结构必须与 `gallery.html` 中对应元素完全一致，CSS 类名一字不差。**

### 步骤 1：PageLoading.vue

对应 `gallery.html` 中 `<div id="page-loading">` 结构：

```vue
<template>
  <div id="page-loading" :class="{ 'fade-out': fading }">
    <div class="pl-spinner"></div>
    <span class="pl-text">正在加载…</span>
  </div>
</template>
```

### 步骤 2：TopBar.vue

对应 `gallery.html` 中 `<div class="topbar">` 结构。HTML 结构**逐行复制**：

```vue
<template>
  <div class="topbar">
    <button class="back-btn" v-show="showBack" @click="$router.back()">&#8592; 返回</button>
    <h1>X Gallery</h1>
    <input v-if="isHome" type="search" class="search-box"
      placeholder="搜索用户…" :value="store.userQuery"
      @input="store.setUserQuery($event.target.value)">
    <span v-if="isHome" style="display:flex;align-items:center;gap:6px;margin-left:8px">
      <span class="sort-divider">排序</span>
      <button class="st" :class="{ active: store.userSort === 'name' }"
        @click="store.setUserSort('name')">名称</button>
      <button class="st" :class="{ active: store.userSort === 'count' }"
        @click="store.setUserSort('count')">数量</button>
      <button class="st ust-recent" :class="{ active: store.userSort === 'recent' }"
        @click="store.setUserSort('recent')">最近</button>
      <span class="sort-divider">|</span>
      <button class="ft fav-nav" :class="{ active: store.favView }"
        @click="goFavorites">&#9829; 收藏夹<span v-if="favCount">{{ favCount }}</span></button>
      <span class="sort-divider">|</span>
      <button class="ft" @click="store.toggleUserSelMode()">多选</button>
    </span>
    <button class="ft" @click="$router.push('/search')" title="搜索媒体">搜索</button>
    <button v-if="apiMode" class="ft" @click="store.toggleDlPanel()" title="下载/更新">&#8681; 更新</button>
    <span class="meta" id="topbar-meta">{{ metaText }}</span>
  </div>
</template>
```

### 步骤 3：ScrollToTop.vue

对应 `gallery.html` 中 `<button id="scroll-top-btn">`：

```vue
<template>
  <button id="scroll-top-btn" :class="{ show: visible }"
    @click="window.scrollTo({ top: 0, behavior: 'smooth' })">&#8593;</button>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
const visible = ref(false)
const onScroll = () => { visible.value = window.scrollY > 400 }
onMounted(() => window.addEventListener('scroll', onScroll, { passive: true }))
onUnmounted(() => window.removeEventListener('scroll', onScroll))
</script>
```

### 步骤 4：Toast.vue

对应 `gallery.html` 中 `<div id="toast">` 的 Dynamic Island 结构。包含两种模式：
- **pill 模式**：缩略图 + 文字 + 撤销按钮 + 进度条（收藏/删除操作后显示）
- **card 模式**：大缩略图网格 + 详情 + 取消/删除按钮（批量删除确认）

```vue
<template>
  <div id="toast" :class="{ 'toast-in': store.toast.show }">
    <div id="toast-box">
      <!-- Card 模式：删除确认 -->
      <div id="toast-card" v-if="store.toast.type === 'card'">
        <div id="toast-card-thumb" :class="thumbClass">
          <img v-for="(m, i) in thumbItems" :key="i" :src="m.src" :alt="m.f">
        </div>
        <div id="toast-card-body">{{ store.toast.data?.body }}</div>
        <div id="toast-card-btns">
          <button id="toast-cancel-btn" @click="cancelToast">取消</button>
          <button id="toast-delete-btn" @click="confirmDelete">删除</button>
        </div>
      </div>
      <!-- Pill 模式：操作反馈 -->
      <div id="toast-pill" v-else-if="store.toast.type === 'pill'">
        <div id="toast-thumb"><img :src="pillThumb" :alt="pillMsg"></div>
        <div id="toast-body">
          <span id="toast-label">{{ store.toast.data?.label }}</span>
          <span id="toast-msg">{{ pillMsg }}</span>
        </div>
        <button v-if="store.toast.data?.undo" id="toast-undo" @click="undoAction">撤销</button>
        <div id="toast-track"><div id="toast-bar" ref="barRef"></div></div>
      </div>
    </div>
  </div>
</template>
```

### 步骤 5：ContextMenu.vue

对应 `gallery.html` 中 `<ul id="ctx-menu">`：

```vue
<template>
  <ul id="ctx-menu" v-show="visible" :style="{ left: x + 'px', top: y + 'px' }">
    <li v-for="item in items" :key="item.label" :class="{ danger: item.danger }"
      @click="handleClick(item)">{{ item.label }}</li>
  </ul>
</template>
```

### 步骤 6：KeyboardHints.vue

对应 `gallery.html` 中 `<div class="kbd-hint">`：

```vue
<template>
  <div class="kbd-hint" :class="{ show: visible }">
    <span><kbd>&#8592;</kbd> <kbd>&#8594;</kbd> 翻页</span>
    <span><kbd>Esc</kbd> 关闭</span>
    <span><kbd>F</kbd> 收藏</span>
    <span><kbd>/</kbd> 搜索</span>
  </div>
</template>
```

### 步骤 7：SelectionBar.vue

对应 `gallery.html` 中 `<div id="sel-bar">`：

```vue
<template>
  <div id="sel-bar" :class="{ active: store.selMode && store.selected.size > 0 }">
    <span id="sel-count">已选 {{ store.selected.size }} 项</span>
    <button id="sel-del-btn" :disabled="store.selected.size === 0"
      @click="deleteSelected">删除选中</button>
  </div>
</template>
```

### 步骤 8：useKeyboard.js

对应 `gallery.js` 中的键盘事件监听逻辑：

```javascript
// 监听按键：
// ← → : lightbox 翻页 (lbNav)
// Esc : 关闭 lightbox / search overlay / dl panel
// F : 收藏当前 lightbox 图片 (lbToggleFav)
// / : 打开搜索 (openSearch)
// Delete/Backspace : 删除选中媒体
```

- [ ] **步骤 9：逐组件验证** — 每个组件创建后在浏览器中确认渲染正确

---

## 任务 4：迁移核心组件 — UserCards

**文件：**
- 新建：`frontend/src/components/UserCards.vue`
- 新建：`frontend/src/components/SkeletonCard.vue`
- 新建：`frontend/src/composables/useVirtualScroll.js`

- [ ] **步骤 1：创建 useVirtualScroll.js**

虚拟滚动 composable，复用 `gallery.js` 中 `_vs` 相关逻辑：
- 观察 `#view-cards` 容器的滚动
- 根据 `scrollTop` 计算可见卡片范围
- 只渲染可见卡片 + 预渲染缓冲区
- 支持动态卡片高度估算

- [ ] **步骤 2：创建 UserCards.vue**

HTML 结构逐行对应 `gallery.html` 中 `<div id="view-cards">` 和卡片模板：

```vue
<template>
  <div id="view-cards" :class="{ 'user-sel-mode': store.selMode }">
    <!-- 骨架屏加载 -->
    <div class="cards-grid" v-if="store.loadingUsers">
      <div v-for="i in 6" :key="i" class="skeleton-card">
        <div class="sk-thumbs"></div>
        <div class="sk-info">
          <div style="flex:1">
            <div class="sk-name"></div>
            <div class="sk-handle"></div>
          </div>
          <div class="sk-badge"></div>
        </div>
      </div>
    </div>
    <!-- 用户卡片网格 -->
    <div class="cards-grid" v-else>
      <div v-for="u in visibleUsers" :key="u.uid" class="card"
        :class="{ 'card-selected': store.selected.has(u.uid) }"
        @click="goUser(u)" @contextmenu.prevent="showCtx($event, u)">
        <!-- 多选复选框 -->
        <div class="card-sel-check">
          <span v-if="store.selected.has(u.uid)">✓</span>
        </div>
        <!-- 缩略图区域：2列网格，最多3张 -->
        <div class="card-thumbs">
          <img v-for="p in u.preview?.slice(0, 3)" :key="p.f"
            :src="thumbPath(u, p)" class="thumb-img" loading="lazy">
        </div>
        <!-- 用户信息 -->
        <div class="card-info">
          <div class="card-info-text">
            <div class="card-name">{{ u.display }}</div>
            <div class="card-handle" v-if="u.screen">@{{ u.screen }}</div>
          </div>
          <div class="card-count">{{ u.count }}</div>
        </div>
      </div>
    </div>
  </div>
</template>
```

**关键 CSS 继承（来自 gallery.css）：**
- `.cards-grid`: `display:grid; grid-template-columns:repeat(auto-fill,minmax(280px,1fr)); gap:16px`
- `.card`: `background:#0A0A0A; border:1px solid #1A1815; border-radius:16px; overflow:hidden; cursor:pointer; transition:all .3s cubic-bezier(.4,0,.2,1)`
- `.card:hover`: `border-color:#3D3529; transform:translateY(-3px); box-shadow:0 12px 40px rgba(0,0,0,.6),0 0 0 1px rgba(201,168,76,.08),0 0 60px rgba(201,168,76,.03)`
- `.card-thumbs`: `display:grid; grid-template-columns:repeat(2,1fr); gap:2px; height:180px; overflow:hidden; background:#050505`
- `.card-info`: `padding:14px 16px; display:flex; align-items:center; gap:10px; height:56px`
- `.card-name`: `font-weight:600; font-size:15px`
- `.card-handle`: `color:#7A7164; font-size:13px`
- `.card-count`: `color:#8B6914; font-size:12px; background:rgba(201,168,76,.08); padding:4px 12px; border-radius:8px; font-weight:600; border:1px solid rgba(201,168,76,.12)`

- [ ] **步骤 3：验证** — 浏览器中确认卡片网格渲染、hover 动效、骨架屏加载状态

---

## 任务 5：迁移核心组件 — UserDetail + MediaGrid

**文件：**
- 新建：`frontend/src/components/UserDetail.vue`
- 新建：`frontend/src/components/MediaGrid.vue`
- 新建：`frontend/src/components/Lightbox.vue`

- [ ] **步骤 1：创建 UserDetail.vue**

对应 `gallery.html` 中 `<div id="view-detail">` 结构：

```vue
<template>
  <div id="view-detail">
    <div class="detail-header">
      <div class="detail-name">{{ user?.display }}</div>
      <div class="detail-meta" v-html="metaHtml"></div>
      <div class="filter-tabs">
        <button class="ft" :class="{ active: store.mediaFilter === 'all' }"
          @click="store.setMediaFilter('all')">全部</button>
        <button class="ft" :class="{ active: store.mediaFilter === 'image' }"
          @click="store.setMediaFilter('image')">图片</button>
        <button class="ft" :class="{ active: store.mediaFilter === 'video' }"
          @click="store.setMediaFilter('video')">视频</button>
        <span class="sort-divider">|</span>
        <button class="st" :class="{ active: store.mediaSort === 'default' }"
          @click="store.setMediaSort('default')">默认</button>
        <button class="st" :class="{ active: store.mediaSort === 'desc' }"
          @click="store.setMediaSort('desc')">最新发布</button>
        <button class="st" :class="{ active: store.mediaSort === 'asc' }"
          @click="store.setMediaSort('asc')">最早发布</button>
        <span class="sort-divider">|</span>
        <button class="ft" @click="store.toggleSelMode()">多选</button>
        <!-- 收藏夹布局切换 -->
        <span v-if="store.favView" class="sort-divider">|</span>
        <span v-if="store.favView" style="display:inline-flex;gap:8px">
          <button class="lt" :class="{ active: store.favLayout === 'flat' }"
            @click="store.setFavLayout('flat')">平铺</button>
          <button class="lt" :class="{ active: store.favLayout === 'grouped' }"
            @click="store.setFavLayout('grouped')">按用户分组</button>
        </span>
      </div>
    </div>
    <!-- 平铺模式 -->
    <MediaGrid v-if="store.favLayout === 'flat' || !store.favView" />
    <!-- 分组模式 -->
    <div v-else id="fav-groups">
      <template v-for="group in favGroups" :key="group.uid">
        <div class="fav-group-head">
          <span class="fav-group-name">{{ group.display }}</span>
          <span class="fav-group-handle" v-if="group.screen">
            <a :href="'https://x.com/' + group.screen" target="_blank" rel="noopener">
              @{{ group.screen }}
            </a>
          </span>
          <span class="fav-group-count">{{ group.items.length }} 项</span>
        </div>
        <MediaGrid :items="group.items" />
      </template>
    </div>
  </div>
</template>
```

**关键 CSS：**
- `#view-detail`: `display:block; padding:0 24px 24px`
- `.detail-header`: `padding:12px 0; border-bottom:1px solid #2A2520; position:sticky; top:52px; background:rgba(0,0,0,.95); backdrop-filter:blur(20px); z-index:9; margin:0 -24px; padding-left:24px; padding-right:24px`
- `.detail-name`: `font-size:22px; font-weight:700; letter-spacing:-.4px`
- `.detail-meta`: `color:#A89880; font-size:14px; margin-top:4px; line-height:1.5`

- [ ] **步骤 2：创建 MediaGrid.vue**

对应 `gallery.html` 中 `<div class="media-grid" id="media-grid">` 结构：

```vue
<template>
  <div class="media-grid" :class="{ 'sel-mode': store.selMode }">
    <div v-for="item in items" :key="item.f" class="media-item"
      :class="{ 'sel-active': store.selected.has(itemKey(item)) }"
      :id="'mi-' + item.f"
      @click="handleClick(item)"
      @contextmenu.prevent="showCtx($event, item)">
      <!-- 收藏心形按钮 -->
      <div class="fav-heart" :class="{ on: isFav(item) }"
        @click.stop="toggleFav(item, $event)">♥</div>
      <!-- 多选复选框 -->
      <div class="sel-check">
        <span v-if="store.selected.has(itemKey(item))">✓</span>
      </div>
      <!-- 媒体内容 -->
      <img v-if="item.t === 'image'" :src="mediaPath(item)" loading="lazy" :alt="item.f">
      <video v-else :src="mediaPath(item)" muted preload="none"></video>
      <!-- 视频播放图标覆盖层 -->
      <div v-if="item.t === 'video'" class="play-ov"></div>
      <!-- 日期标签 -->
      <span v-if="item.ts" class="media-item-date">{{ fmtDate(item.ts) }}</span>
    </div>
  </div>
</template>
```

**关键 CSS：**
- `.media-grid`: `display:grid; grid-template-columns:repeat(auto-fill,minmax(200px,1fr)); gap:3px`
- `.media-item`: `position:relative; aspect-ratio:1; overflow:hidden; background:#050505; cursor:pointer; border-radius:4px; transition:all .3s cubic-bezier(.4,0,.2,1)`
- `.media-item:hover`: `transform:scale(1.04); z-index:2; border-radius:8px; box-shadow:0 12px 40px rgba(0,0,0,.6),0 0 0 1px rgba(201,168,76,.12)`
- `.play-ov::after`: 52px 圆形播放图标（使用内联 SVG data URI）
- `.fav-heart`: 32px 圆形，hover 时 opacity:1，`.on` 状态粉色 `#f91880`
- `.sel-check`: 24px 圆角方块，选中时 `background:#C9A84C`

- [ ] **步骤 3：创建 Lightbox.vue**

对应 `gallery.html` 中 `<div id="lightbox">` 结构：

```vue
<template>
  <Teleport to="body">
    <div id="lightbox" :class="{ active: store.lightbox.open }" @click="close">
      <button class="lb-btn" id="lb-prev" @click.stop="nav(-1)">&#8249;</button>
      <img v-if="currentItem?.t !== 'video'" id="lb-media" :src="mediaUrl" :alt="currentItem?.f">
      <video v-else id="lb-media" class="lb-video" :src="mediaUrl" controls autoplay></video>
      <button class="lb-btn" id="lb-next" @click.stop="nav(1)">&#8250;</button>
      <button id="lb-close" @click.stop="close">&#x2715;</button>
      <button id="lb-fav" :class="{ on: isCurrentFav }"
        @click.stop="toggleFav">&#9829;</button>
      <div id="lb-counter">{{ store.lightbox.index + 1 }} / {{ store.lightbox.files.length }}</div>
      <a v-if="currentItem?.tid" id="lb-tweet"
        :href="'https://x.com/i/status/' + currentItem.tid" target="_blank" rel="noopener"
        @click.stop>查看推文 &#8599;</a>
    </div>
  </Teleport>
</template>
```

**关键 CSS：**
- `#lightbox.active`: `display:flex; position:fixed; inset:0; background:rgba(0,0,0,.97); z-index:100`
- `#lb-media`: `max-width:90vw; max-height:90vh; object-fit:contain; border-radius:6px`
- `.lb-btn`: `position:fixed; top:50%; transform:translateY(-50%); background:rgba(201,168,76,.08); border:1px solid rgba(201,168,76,.15); color:#C9A84C; font-size:28px; padding:12px 18px; border-radius:12px; backdrop-filter:blur(10px)`
- `#lb-close`: `position:fixed; top:16px; right:20px`
- `#lb-counter`: `position:fixed; bottom:20px; left:50%; transform:translateX(-50%)`
- `#lb-tweet`: `position:fixed; bottom:20px; right:80px`
- `#lb-fav`: `position:fixed; top:16px; left:20px; border-radius:50%`

- [ ] **步骤 4：逐组件验证** — 骨架屏 → 卡片列表 → 点击进入详情 → 媒体网格 → 点击打开 lightbox

---

## 任务 6：创建高级搜索页面

**文件：**
- 新建：`frontend/src/components/SearchPage.vue`
- 新建：`frontend/src/composables/useClipboard.js`

**SearchPage.vue** 对应 `gallery.html` 中 `<div id="search-overlay">` 的完整结构。搜索浮层是全屏 overlay，不是路由页面——但 Vue 版改为路由页面 `/search`，保持相同视觉效果。

- [ ] **步骤 1：创建 SearchPage.vue 基础结构**

HTML 结构逐行对应 `gallery.html` 中的搜索浮层：

```vue
<template>
  <div id="search-overlay" style="display:flex">
    <div id="search-panel">
      <div id="search-header">
        <span id="search-title">搜索媒体</span>
        <button id="search-close" @click="$router.back()">&#x2715;</button>
      </div>
      <div id="search-tabs">
        <button class="st" :class="{ active: store.searchTab === 'text' }"
          @click="store.searchTab = 'text'">文搜图</button>
        <button class="st" :class="{ active: store.searchTab === 'image' }"
          @click="store.searchTab = 'image'">以图搜图</button>
      </div>
      <!-- 文搜图面板 -->
      <div id="search-text-panel" v-show="store.searchTab === 'text'">
        <input type="search" id="search-text-input" placeholder="输入关键词搜索图片…"
          v-model="textQuery" :disabled="!store.modelReady">
      </div>
      <!-- 以图搜图面板 -->
      <div id="search-image-panel" v-show="store.searchTab === 'image'">
        <div id="search-drop-zone" v-show="!previewUrl"
          @click="$refs.fileInput.click()"
          @dragover.prevent @drop.prevent="onDrop">
          <span id="search-drop-icon">&#8681;</span>
          <span id="search-drop-text">点击或拖拽图片到此处</span>
          <input type="file" ref="fileInput" accept="image/*" style="display:none"
            @change="onFileSelect">
        </div>
        <img id="search-preview" v-if="previewUrl" :src="previewUrl" alt="preview"
          @click="clearPreview" style="cursor:pointer">
      </div>
      <!-- 搜索结果 -->
      <div id="search-results">
        <div v-if="store.searchLoading" id="search-loading">
          <div class="search-spinner"></div>搜索中…
        </div>
        <div v-else-if="store.modelLoading" id="search-loading">
          <div class="search-spinner"></div>正在加载搜索模型，首次约需 5-10 秒…
        </div>
        <div v-else-if="!store.modelReady && store.modelStatus === 'disabled'"
          style="padding:60px 20px;text-align:center;color:#7A7164;font-size:14px;line-height:1.8">
          搜索功能未启用<br>
          <span style="font-size:12px;color:#4A4035">在配置文件中设置
            <code style="background:rgba(201,168,76,.1);padding:2px 6px;border-radius:4px;color:#C9A84C">
              "vector_mode": true
            </code> 以启用</span>
        </div>
        <div v-else-if="store.searchResults.length === 0 && !store.searchQuery"
          style="padding:40px;text-align:center;color:#7A7164"></div>
        <div v-else-if="store.searchResults.length === 0"
          style="padding:40px;text-align:center;color:#7A7164">没有找到结果</div>
        <div v-else class="media-grid" id="search-results-grid">
          <div v-for="item in store.searchResults" :key="item.uid + item.f"
            class="media-item" @click="goResult(item)">
            <img :src="thumbPath(item)" loading="lazy" :alt="item.f">
            <div v-if="item.t === 'video'" class="play-ov"></div>
            <span v-if="item.score" class="media-item-date" style="opacity:1">
              相关度 {{ Math.round(item.score * 100) }}%
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
```

**关键 CSS（直接来自 gallery.css）：**
- `#search-overlay`: `position:fixed; inset:0; background:rgba(0,0,0,.92); z-index:180; display:flex; align-items:stretch; justify-content:center; backdrop-filter:blur(16px)`
- `#search-panel`: `background:#0A0A0A; width:100%; max-width:900px; height:100%; display:flex; flex-direction:column; overflow:hidden`
- `#search-header`: `display:flex; align-items:center; justify-content:space-between; padding:16px 24px; border-bottom:1px solid #1A1815`
- `#search-text-input`: `width:100%; background:#050505; border:1px solid #1A1815; border-radius:10px; color:#E8E0D0; padding:12px 16px; font-size:15px`
- `#search-drop-zone`: `border:2px dashed #1A1815; border-radius:12px; padding:32px; text-align:center; cursor:pointer`
- `#search-results .media-grid`: `grid-template-columns:repeat(auto-fill,minmax(120px,1fr)); gap:4px`

- [ ] **步骤 2：实现 useClipboard.js**

剪切板粘贴逻辑（对应 `gallery.js` 中的粘贴事件处理）：

```javascript
// 监听 document paste 事件
// 检查 clipboardData.items 中是否有 image 类型
// 如果有，提取 File 对象，触发以图搜图
export function useClipboard(onImagePaste) {
  const handler = (e) => {
    const items = e.clipboardData?.items
    if (!items) return
    for (const item of items) {
      if (item.type.startsWith('image/')) {
        e.preventDefault()
        const file = item.getAsFile()
        if (file) onImagePaste(file)
        return
      }
    }
  }
  onMounted(() => document.addEventListener('paste', handler))
  onUnmounted(() => document.removeEventListener('paste', handler))
}
```

- [ ] **步骤 3：实现搜索防抖和 API 调用**

文搜图：400ms 防抖，调用 `GET /api/search?q=...&limit=100`
以图搜图：直接 POST 图片二进制到 `/api/search-image?limit=100`

- [ ] **步骤 4：实现搜索结果跳转**

点击搜索结果 → 关闭搜索页 → 路由跳转到 `/user/:uid/:filename` → UserDetail 自动定位到对应图片

- [ ] **步骤 5：验证完整搜索流程** — 文搜图、以图搜图、剪切板粘贴、结果跳转

---

## 任务 7：实现搜索结果定位高亮

**文件：**
- 修改：`frontend/src/components/UserDetail.vue`
- 修改：`frontend/src/components/MediaGrid.vue`

**功能：**
- 从搜索结果跳转到 `/user/:uid/:filename`
- UserDetail 检测 route params 中的 `filename`
- 调用 `store.loadMedia(uid)` 加载媒体列表
- 找到目标 item 的索引
- 调用 `scrollIntoView({ behavior: 'smooth', block: 'center' })` 滚动到目标
- 添加高亮样式：金色边框 + 脉冲动画，持续 3 秒后消失

- [ ] **步骤 1：在 MediaGrid.vue 中添加高亮逻辑**

```javascript
// 接收 highlight prop (filename)
// onMounted / watch: 如果 highlight 存在，找到对应元素
// 添加 .highlighted class
// 3 秒后移除

// CSS（添加到 style.css）：
// .media-item.highlighted {
//   outline: 3px solid #C9A84C;
//   outline-offset: -3px;
//   animation: highlight-pulse 0.6s ease-in-out 3;
//   z-index: 5;
// }
// @keyframes highlight-pulse {
//   0%, 100% { outline-color: #C9A84C; }
//   50% { outline-color: rgba(201,168,76,0.3); }
// }
```

- [ ] **步骤 2：验证跳转 + 高亮流程** — 从搜索结果点击 → 页面跳转 → 自动滚动 → 高亮显示

---

## 任务 8：创建下载面板

**文件：**
- 新建：`frontend/src/components/DownloadPanel.vue`

对应 `gallery.html` 中 `<div id="dl-overlay">` + `<div id="dl-panel">` 结构。

- [ ] **步骤 1：创建 DownloadPanel.vue**

HTML 结构逐行对应：

```vue
<template>
  <Teleport to="body">
    <div id="dl-overlay" :class="{ open: store.dlOpen }" @click="store.toggleDlPanel()"></div>
    <div id="dl-panel" :class="{ open: store.dlOpen }">
      <div id="dl-header">
        <span id="dl-title">&#8681; 下载 / 更新</span>
        <button id="dl-close" @click="store.toggleDlPanel()">&#x2715;</button>
      </div>
      <div id="dl-tabs">
        <button class="dl-tab" :class="{ active: store.dlCmd === 'user' }"
          @click="store.dlCmd = 'user'">用户媒体</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'tweet' }"
          @click="store.dlCmd = 'tweet'">推文</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'likes' }"
          @click="store.dlCmd = 'likes'">喜欢</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'merge-db' }"
          @click="store.dlCmd = 'merge-db'">合并DB</button>
      </div>
      <!-- 表单内容（根据 dlCmd 切换） -->
      <div id="dl-form">
        <!-- user 模式 -->
        <template v-if="store.dlCmd === 'user'">
          <div class="dl-field">
            <label>用户名</label>
            <input type="text" v-model="dlUsername" placeholder="@handle">
          </div>
          <div class="dl-field">
            <label>限制数量 (0=全部)</label>
            <input type="number" v-model.number="dlLimit" value="0" min="0">
          </div>
          <label class="dl-check-row">
            <input type="checkbox" v-model="dlFull"> 完整重新扫描 (--full)
          </label>
          <div class="dl-field">
            <label>媒体类型</label>
            <div class="dl-radio-row">
              <label><input type="radio" v-model="dlMediaType" value="all"> 全部</label>
              <label><input type="radio" v-model="dlMediaType" value="image"> 仅图片</label>
              <label><input type="radio" v-model="dlMediaType" value="video"> 仅视频</label>
            </div>
          </div>
        </template>
        <!-- tweet / likes / merge-db 模式类似 -->
      </div>
      <div id="dl-actions">
        <button id="dl-start-btn" :disabled="store.dlRunning" @click="startTask">&#9654; 开始</button>
        <span id="dl-status">{{ dlStatusText }}</span>
      </div>
      <div id="dl-log-wrap">
        <div id="dl-log">
          <div v-for="(line, i) in store.dlLog" :key="i" :class="line.cls">{{ line.text }}</div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
```

**关键 CSS：**
- `#dl-panel.open`: `display:flex; animation:dl-panel-in .22s cubic-bezier(0.34,1.56,0.64,1) both`
- `#dl-panel`: `width:min(520px,calc(100vw - 32px)); max-height:min(740px,calc(100vh - 48px)); background:#0A0A0A; border:1px solid #2A2520; border-radius:20px`
- `#dl-start-btn`: `background:linear-gradient(135deg,#C9A84C,#A68A30); color:#0A0A0A; font-weight:700`
- `#dl-log`: `font-family:ui-monospace,"Cascadia Code","SF Mono",monospace; font-size:11.5px; color:#7A7164; background:#050505`

- [ ] **步骤 2：验证** — 点击「更新」按钮 → 面板弹出 → 选择命令 → 填写表单 → 开始 → 实时日志流

---

## 任务 9：构建和集成

**文件：**
- 修改：`xdl/serve.py`
- 修改：`xdl/gallery.py`
- 修改：`pyproject.toml`

- [ ] **步骤 1：构建前端**

```bash
cd frontend && npm run build
```

- [ ] **步骤 2：将构建产物复制到 `xdl/static/dist/`**

```bash
mkdir -p xdl/static/dist
cp -r frontend/dist/* xdl/static/dist/
```

- [ ] **步骤 3：修改 serve.py**

在 `_serve_gallery` 方法中，优先返回 Vue 构建产物：

```python
def _serve_gallery(self, head_only: bool = False) -> None:
    """优先返回 Vue SPA 构建产物，fallback 到旧 gallery.html"""
    dist_html = (resources.files("xdl") / "static" / "dist" / "index.html")
    if dist_html.is_file():
        html = dist_html.read_text(encoding="utf-8")
    else:
        from .gallery import build_gallery_html
        html = build_gallery_html()
    self._send(200, "text/html; charset=utf-8", html.encode("utf-8"), head_only=head_only)
```

在 `_handle` 方法中，添加静态文件服务路由：

```python
elif path.startswith("/assets/"):
    # Vue 构建产物中的 CSS/JS 文件
    self._serve_static_file(path[len("/assets/"):], head_only)
```

添加 `_serve_static_file` 方法：

```python
def _serve_static_file(self, name: str, head_only: bool = False) -> None:
    """服务 dist/assets/ 下的静态文件"""
    try:
        f = (resources.files("xdl") / "static" / "dist" / "assets" / name)
        if not f.is_file():
            self._send(404, "text/plain", b"Not found")
            return
        data = f.read_bytes()
        ctype = _guess_ctype(name)
        self._send(200, ctype, data, head_only=head_only)
    except Exception:
        self._send(404, "text/plain", b"Not found")
```

- [ ] **步骤 4：修改 gallery.py**

`build_gallery_html()` 改为读取 `dist/index.html` 并注入配置变量：

```python
def build_gallery_html(*, media_base: str = "/media", thumb_base: str = "/thumb") -> str:
    """Build and return the complete gallery HTML string (API-only mode)."""
    dist_index = (resources.files("xdl") / "static" / "dist" / "index.html")
    if dist_index.is_file():
        html = dist_index.read_text(encoding="utf-8")
        # 注入配置变量（替换 %VAR% 占位符）
        html = html.replace('%MEDIA_BASE%', media_base)
        html = html.replace('%THUMB_BASE%', thumb_base)
        return html

    # fallback 到旧 gallery.html
    config_js = '\n'.join((
        "let USERS = [];",
        "const _API_MODE = true;",
        f'const _MEDIA_BASE = "{media_base}";',
        f'const _THUMB_BASE = "{thumb_base}";',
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

- [ ] **步骤 5：更新 `frontend/src/config.js`**

创建配置注入机制。Vite 构建时通过 `define` 注入环境变量：

```javascript
// frontend/src/config.js
// 这些值在 serve.py 注入 HTML 时替换
export const MEDIA_BASE = import.meta.env.VITE_MEDIA_BASE || '%MEDIA_BASE%'
export const THUMB_BASE = import.meta.env.VITE_THUMB_BASE || '%THUMB_BASE%'
export const API_MODE = true
```

在 `vite.config.js` 中添加 `define`：

```javascript
export default defineConfig({
  // ...
  define: {
    __MEDIA_BASE__: JSON.stringify(process.env.VITE_MEDIA_BASE || '%MEDIA_BASE%'),
    __THUMB_BASE__: JSON.stringify(process.env.VITE_THUMB_BASE || '%THUMB_BASE%'),
  },
})
```

- [ ] **步骤 6：更新 pyproject.toml package-data**

```toml
[tool.setuptools.package-data]
xdl = ["static/*", "static/dist/*", "static/dist/assets/*"]
```

- [ ] **步骤 7：端到端验证**

```bash
pip install -e .
xdl serve <db文件>
# 浏览器访问，验证：
# 1. 页面加载（黑色背景 + Inter 字体）
# 2. 用户卡片网格显示
# 3. 点击卡片进入详情页
# 4. 媒体网格显示
# 5. 点击图片打开 lightbox
# 6. 搜索功能正常
# 7. 下载面板正常
```

---

## 任务 10：清理旧文件

- [ ] **步骤 1：确认新版本稳定后，删除旧文件**

```bash
# 保留作为 fallback，不删除
# xdl/static/gallery.html
# xdl/static/gallery.css
# xdl/static/gallery.js
```

- [ ] **步骤 2：更新 gallery.py 中的 fallback 引用**

确保 `build_gallery_html()` 在 `dist/index.html` 不存在时能正确 fallback 到旧 `gallery.html`。

- [ ] **步骤 3：最终验证**

```bash
pip install -e .
xdl doctor
python -c "from xdl import __version__; print(__version__)"
xdl serve <db文件>
# 浏览器访问，验证所有功能
```

---

## 设计约束备忘

### 颜色系统（来自 gallery.css）
- 主背景：`#000`
- 卡片/面板背景：`#0A0A0A`
- 深色背景：`#050505`
- 主要强调色：`#C9A84C`（金色）
- 强调色渐变：`linear-gradient(135deg, #C9A84C, #A68A30)`
- 主文字：`#E8E0D0`
- 次要文字：`#B0A898`
- 弱化文字：`#7A7164`
- 极弱文字：`#4A4035`
- 占位符：`#6B5E50`
- 边框：`#2A2520`（主）/ `#1A1815`（次）
- Hover 边框：`#3D3529`
- 错误/删除：`#C43535`
- 成功：`#4A8C5C`
- 收藏粉色：`#f91880`

### 字体系统
- 主字体：`"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`
- 等宽字体：`ui-monospace, "Cascadia Code", "SF Mono", monospace`

### 间距系统
- 页面 padding：`24px`
- 卡片间距：`16px`
- 媒体网格间距：`3px`
- 按钮 padding：`5px 14px`（ft）/ `4px 12px`（st）
- 圆角：`8px`（按钮）/ `10px`（输入框）/ `12px`（面板）/ `16px`（卡片）/ `20px`（dl-panel）/ `50%`（圆形）

### 动画系统
- 卡片 hover：`transition: all .3s cubic-bezier(.4, 0, .2,1)`
- 弹性动画：`cubic-bezier(0.34, 1.56, 0.64, 1)`
- Toast 入场：`transition: transform 0.5s cubic-bezier(0.34,1.56,0.64,1), opacity 0.3s ease`
- Lightbox fade：`transition: opacity .25s`
- 心形弹跳：`animation: heart-bounce-kf 0.38s cubic-bezier(0.34,1.56,0.64,1)`

### 玻璃效果（Glassmorphism）
```css
background: rgba(0,0,0,.95);
backdrop-filter: blur(24px) saturate(1.2);
-webkit-backdrop-filter: blur(24px) saturate(1.2);
```

### 响应式断点
- `≤768px`：卡片单列、搜索框全宽、media-grid `minmax(140px,1fr)`
- `≤480px`：media-grid 2列固定、卡片缩略图 aspect-ratio 3/2
