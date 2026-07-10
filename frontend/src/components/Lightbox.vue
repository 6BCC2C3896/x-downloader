<template>
  <Teleport to="body">
    <div id="lightbox" :class="{ active: store.lightbox.open, dragging: isDragging }" @click="close" @wheel.prevent="onWheel"
      @mousemove="onDragMove" @mouseup="onDragEnd" @mouseleave="onDragEnd">
      <button class="lb-btn" id="lb-prev" @click.stop="nav(-1)">&#8249;</button>
      <img v-if="currentItem && currentItem.t !== 'video'" id="lb-media"
        :src="mediaUrl" :alt="currentItem?.f" @click.stop
        @mousedown.prevent="onDragStart"
        :style="{ transform: `translate(${posX}px, ${posY}px) scale(${scale})` }">
      <video v-else-if="currentItem" id="lb-media" class="lb-video"
        :src="mediaUrl" controls autoplay @click.stop></video>
      <button class="lb-btn" id="lb-next" @click.stop="nav(1)">&#8250;</button>
      <button id="lb-close" @click.stop="close">&#x2715;</button>
      <button id="lb-fav" :class="{ on: isCurrentFav }"
        @click.stop="toggleFav">&#9829;</button>
      <div id="lb-counter">{{ store.lightbox.index + 1 }} / {{ store.lightbox.total || store.lightbox.files.length }}</div>
      <div v-if="currentItem?.txt" id="lb-tweet-text" @click.stop>{{ currentItem.txt }}</div>
      <a v-if="currentItem?.tid && !store.isImportedItem(currentItem)" id="lb-tweet"
        :href="'https://x.com/i/status/' + currentItem.tid" target="_blank" rel="noopener"
        @click.stop style="display:block !important">查看推文 &#8599;</a>
      <button id="lb-user" @click.stop="goUser">查看用户</button>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const router = useRouter()
const MEDIA_BASE = '/media'

const scale = ref(1)
const posX = ref(0)
const posY = ref(0)
const isDragging = ref(false)
const dragStartX = ref(0)
const dragStartY = ref(0)
const startPosX = ref(0)
const startPosY = ref(0)
const MIN_SCALE = 1
const MAX_SCALE = 5
const ZOOM_STEP = 0.15

const currentItem = computed(() => {
  const files = store.lightbox.files
  const idx = store.lightbox.index
  return files[idx] || null
})

const mediaUrl = computed(() => {
  if (!currentItem.value) return ''
  const uid = currentItem.value.uid || ''
  return `${MEDIA_BASE}/${encodeURIComponent(uid)}/${encodeURIComponent(currentItem.value.f)}`
})

const isCurrentFav = computed(() => {
  if (!currentItem.value) return false
  return store.isFav(currentItem.value.uid, currentItem.value.f)
})

function close() {
  store.lightbox = { open: false, files: [], index: 0 }
}

function goUser() {
  if (!currentItem.value) return
  const uid = currentItem.value.uid || ''
  const f = currentItem.value.f
  close()
  router.push(`/user/${encodeURIComponent(uid)}/${encodeURIComponent(f)}`)
}

function nav(dir) {
  const files = store.lightbox.files
  const idx = store.lightbox.index + dir
  if (idx < 0) return
  if (idx < files.length) {
    store.lightbox = { ...store.lightbox, index: idx }
  } else if (store.lightbox.total && files.length < store.lightbox.total) {
    store.loadMoreLightboxMedia()
  }
}

function toggleFav() {
  if (!currentItem.value) return
  const wasFav = store.isFav(currentItem.value.uid, currentItem.value.f)
  store.toggleFav(currentItem.value.uid, currentItem.value)
  const isFav = !wasFav
  store.showFavToast(
    mediaUrl.value,
    isFav ? '❤️ 已收藏' : '🩶 已取消收藏',
    currentItem.value.f
  )
}

function resetZoom() {
  scale.value = 1
  posX.value = 0
  posY.value = 0
}

function onWheel(e) {
  if (currentItem.value?.t === 'video') return
  const rect = e.currentTarget.getBoundingClientRect()
  const cx = rect.left + rect.width / 2
  const cy = rect.top + rect.height / 2
  const mx = e.clientX - cx
  const my = e.clientY - cy

  const oldScale = scale.value
  const delta = e.deltaY > 0 ? -ZOOM_STEP : ZOOM_STEP
  let newScale = oldScale + delta
  if (newScale < MIN_SCALE) newScale = MIN_SCALE
  if (newScale > MAX_SCALE) newScale = MAX_SCALE

  if (newScale !== oldScale) {
    posX.value = mx - (newScale * (mx - posX.value)) / oldScale
    posY.value = my - (newScale * (my - posY.value)) / oldScale
    scale.value = newScale
  }

  if (scale.value <= MIN_SCALE) {
    resetZoom()
  }
}

function onDragStart(e) {
  if (currentItem.value?.t === 'video') return
  if (scale.value <= MIN_SCALE) return
  isDragging.value = true
  dragStartX.value = e.clientX
  dragStartY.value = e.clientY
  startPosX.value = posX.value
  startPosY.value = posY.value
}

function onDragMove(e) {
  if (!isDragging.value) return
  posX.value = startPosX.value + (e.clientX - dragStartX.value)
  posY.value = startPosY.value + (e.clientY - dragStartY.value)
}

function onDragEnd() {
  isDragging.value = false
}

watch(currentItem, resetZoom)
watch(() => store.lightbox.open, (open) => {
  if (!open) resetZoom()
})
watch(() => store.lightbox.index, (idx) => {
  const lb = store.lightbox
  if (!lb.open) return
  const total = lb.total || lb.files.length
  if (lb.files.length < total && idx >= lb.files.length - 20) {
    store.loadMoreLightboxMedia()
  }
})

function onKeydown(e) {
  if (!store.lightbox.open) return
  if (e.key === 'Escape') close()
  if (e.key === 'ArrowLeft') nav(-1)
  if (e.key === 'ArrowRight') nav(1)
  if (e.key === 'f' || e.key === 'F') toggleFav()
}

onMounted(() => document.addEventListener('keydown', onKeydown))
onUnmounted(() => document.removeEventListener('keydown', onKeydown))
</script>

<style scoped>
#lb-tweet-text {
  position: absolute;
  bottom: 64px;
  left: 50%;
  transform: translateX(-50%);
  max-width: 80%;
  max-height: 120px;
  overflow-y: auto;
  padding: 10px 16px;
  background: rgba(0, 0, 0, 0.65);
  color: #E8E0D0;
  font-size: 14px;
  line-height: 1.5;
  border-radius: 8px;
  white-space: pre-wrap;
  word-break: break-word;
  pointer-events: auto;
}
</style>
