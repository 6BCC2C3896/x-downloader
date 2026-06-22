<template>
  <Teleport to="body">
    <div id="lightbox" :class="{ active: store.lightbox.open }" @click="close">
      <button class="lb-btn" id="lb-prev" @click.stop="nav(-1)">&#8249;</button>
      <img v-if="currentItem && currentItem.t !== 'video'" id="lb-media"
        :src="mediaUrl" :alt="currentItem?.f" @click.stop>
      <video v-else-if="currentItem" id="lb-media" class="lb-video"
        :src="mediaUrl" controls autoplay @click.stop></video>
      <button class="lb-btn" id="lb-next" @click.stop="nav(1)">&#8250;</button>
      <button id="lb-close" @click.stop="close">&#x2715;</button>
      <button id="lb-fav" :class="{ on: isCurrentFav }"
        @click.stop="toggleFav">&#9829;</button>
      <div id="lb-counter">{{ store.lightbox.index + 1 }} / {{ store.lightbox.files.length }}</div>
      <a v-if="currentItem?.tid" id="lb-tweet"
        :href="'https://x.com/i/status/' + currentItem.tid" target="_blank" rel="noopener"
        @click.stop style="display:block !important">查看推文 &#8599;</a>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, onMounted, onUnmounted } from 'vue'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const MEDIA_BASE = '/media'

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

function nav(dir) {
  const files = store.lightbox.files
  const idx = store.lightbox.index + dir
  if (idx >= 0 && idx < files.length) {
    store.lightbox = { ...store.lightbox, index: idx }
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
