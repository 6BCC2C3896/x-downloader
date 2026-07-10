<template>
  <div class="search-page">
    <div class="search-page-inner">
      <div id="search-tabs">
        <button class="st" :class="{ active: store.searchTab === 'text' }"
          @click="store.searchTab = 'text'">文搜图</button>
        <button class="st" :class="{ active: store.searchTab === 'image' }"
          @click="store.searchTab = 'image'">以图搜图</button>
      </div>
      <div id="search-text-panel" v-show="store.searchTab === 'text'">
        <input type="search" id="search-text-input" placeholder="输入关键词搜索图片…"
          v-model="textQuery" :disabled="!store.modelReady">
      </div>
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
      <div id="search-results">
        <div v-if="store.modelLoading" id="search-loading">
          <div class="search-spinner"></div>正在加载搜索模型，首次约需 5-10 秒…
        </div>
        <div v-else-if="store.searchLoading" id="search-loading">
          <div class="search-spinner"></div>搜索中…
        </div>
        <div v-else-if="!store.modelReady && store.modelStatus === 'disabled'"
          class="search-hint">
          搜索功能未启用<br>
          <span class="search-hint-sub">在配置文件中设置
            <code class="search-code">"vector_mode": true</code>
            以启用</span>
        </div>
        <div v-else-if="!store.modelReady && store.modelStatus === 'not_installed'"
          class="search-hint">
          AI 扩展未安装<br>
          <span class="search-hint-sub">语义搜索需要 CLIP 模型。请运行：
            <code class="search-code">pip install -e ".[ai]"</code><br>
            然后在配置中设置 <code class="search-code">"vector_mode": true</code></span>
        </div>
        <div v-else-if="!store.modelReady && store.modelStatus === 'error'"
          class="search-hint search-hint-error">
          模型加载失败<br>
          <button class="ft" style="margin-top:12px" @click="store.warmupModel()">重试</button>
        </div>
        <!-- Embedding computation progress -->
        <div v-else-if="store.embedRunning" id="search-loading">
          <div class="search-spinner"></div>{{ store.embedProgress || '计算中…' }}
        </div>
        <div v-else-if="store.modelReady && store.searchResults.length === 0 && !store.searchQuery"
          class="search-hint">
          输入关键词或上传图片开始搜索<br>
          <span class="search-hint-sub" v-if="store.embedProgress && !store.embedRunning">
            {{ store.embedProgress }}
          </span>
        </div>
        <div v-else-if="store.searchResults.length === 0"
          class="search-hint">没有找到结果</div>
        <div v-else class="media-grid" id="search-results-grid">
          <div v-for="item in store.searchResults" :key="item.uid + item.f"
            class="media-item" @click="openLightbox(item)"
            @contextmenu.prevent="showCtx($event, item)">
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

<script setup>
import { ref, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const router = useRouter()

const textQuery = ref('')
const previewUrl = ref(null)
const previewFile = ref(null)
let searchTimer = null

const THUMB_BASE = '/thumb'

function thumbPath(item) {
  const uid = item.uid || ''
  return `${THUMB_BASE}/${encodeURIComponent(uid)}/${encodeURIComponent(item.f)}`
}

watch(textQuery, (q) => {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    if (!q.trim()) {
      store.searchResults = []
      store.searchQuery = ''
      return
    }
    store.search(q.trim())
  }, 400)
})

function onFileSelect(e) {
  const file = e.target.files[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = (ev) => {
    previewUrl.value = ev.target.result
    previewFile.value = file
    store.searchImage(file)
  }
  reader.readAsDataURL(file)
}

function onDrop(e) {
  const file = e.dataTransfer.files[0]
  if (!file || !file.type.startsWith('image/')) return
  const reader = new FileReader()
  reader.onload = (ev) => {
    previewUrl.value = ev.target.result
    previewFile.value = file
    store.searchImage(file)
  }
  reader.readAsDataURL(file)
}

function clearPreview() {
  previewUrl.value = null
  previewFile.value = null
  store.searchResults = []
}

function openLightbox(item) {
  const idx = store.searchResults.findIndex(i => i.uid === item.uid && i.f === item.f)
  store.lightbox = {
    open: true,
    files: store.searchResults,
    index: idx >= 0 ? idx : 0,
    total: store.searchResults.length,
  }
}

function showCtx(e, item) {
  const isFav = store.isFav(item.uid, item.f)
  const menuItems = [
    ...(item.tid ? [{ label: '查看推文', action: 'tweet' }] : []),
    { label: '查看用户', action: 'user' },
    { label: isFav ? '取消收藏' : '收藏', action: 'fav' },
    { label: '复制链接', action: 'copy' },
  ]
  const ctxMenu = document.getElementById('ctx-menu')
  if (!ctxMenu) return
  ctxMenu.innerHTML = ''
  menuItems.forEach(menuItem => {
    const li = document.createElement('li')
    li.textContent = menuItem.label
    li.addEventListener('click', () => {
      ctxMenu.style.display = 'none'
      if (menuItem.action === 'tweet') {
        window.open(`https://x.com/i/status/${item.tid}`, '_blank')
      } else if (menuItem.action === 'user') {
        router.push(`/user/${encodeURIComponent(item.uid)}/${encodeURIComponent(item.f)}`)
      } else if (menuItem.action === 'fav') {
        const wasFav = store.isFav(item.uid, item.f)
        store.toggleFav(item.uid, item)
        const isFavNow = !wasFav
        store.showFavToast(
          thumbPath(item),
          isFavNow ? '❤️ 已收藏' : '🩶 已取消收藏',
          item.f
        )
      } else if (menuItem.action === 'copy') {
        navigator.clipboard.writeText(`${THUMB_BASE.replace('/thumb', '/media')}/${encodeURIComponent(item.uid)}/${encodeURIComponent(item.f)}`)
      }
    })
    ctxMenu.appendChild(li)
  })
  ctxMenu.style.display = 'block'
  ctxMenu.style.left = e.clientX + 'px'
  ctxMenu.style.top = e.clientY + 'px'
  const closeCtx = (ev) => {
    if (!ctxMenu.contains(ev.target)) {
      ctxMenu.style.display = 'none'
      document.removeEventListener('click', closeCtx)
    }
  }
  setTimeout(() => document.addEventListener('click', closeCtx), 0)
}

function onPaste(e) {
  const items = e.clipboardData?.items
  if (!items) return
  for (const item of items) {
    if (item.type.startsWith('image/')) {
      e.preventDefault()
      const file = item.getAsFile()
      if (file) {
        const reader = new FileReader()
        reader.onload = (ev) => {
          previewUrl.value = ev.target.result
          previewFile.value = file
          store.searchImage(file)
        }
        reader.readAsDataURL(file)
      }
      return
    }
  }
}

onMounted(() => {
  if (!store.modelReady && store.modelStatus !== 'disabled') {
    store.warmupModel()
  }
  document.addEventListener('paste', onPaste)
})

onUnmounted(() => {
  document.removeEventListener('paste', onPaste)
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<style scoped>
.search-page {
  padding: 0 24px 24px;
}
.search-page-inner {
  width: 100%;
}
.search-hint {
  padding: 60px 20px;
  text-align: center;
  color: var(--fg-dim, #7A7164);
  font-size: 14px;
  line-height: 1.8;
}
.search-hint-error {
  color: #C43535;
}
.search-hint-sub {
  font-size: 12px;
  color: var(--fg-faint, #4A4035);
}
.search-code {
  background: rgba(201,168,76,.1);
  padding: 2px 6px;
  border-radius: 4px;
  color: var(--accent, #C9A84C);
  font-size: 12px;
}
</style>
