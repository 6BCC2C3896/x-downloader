<template>
  <div id="view-detail">
    <div class="detail-header">
      <div class="detail-name">{{ user?.display || '' }}</div>
      <div class="detail-meta" v-if="user">
        <a v-if="user.screen" class="handle-link" target="_blank" rel="noopener"
          :href="`https://x.com/${encodeURIComponent(user.screen)}`">@{{ user.screen }}</a>
        <span> · {{ mediaTotal }} 项</span>
      </div>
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
        <template v-if="store.favView">
          <span class="sort-divider">|</span>
          <span style="display:inline-flex;gap:8px">
            <button class="lt" :class="{ active: store.favLayout === 'flat' }"
              @click="store.setFavLayout('flat')">平铺</button>
            <button class="lt" :class="{ active: store.favLayout === 'grouped' }"
              @click="store.setFavLayout('grouped')">按用户分组</button>
          </span>
        </template>
      </div>
    </div>
    <div v-if="store.loadingMedia" class="media-grid">
      <div v-for="i in 12" :key="i" class="skeleton-media"></div>
    </div>
    <MediaGrid v-else :items="mediaItems" :highlight="props.filename" />
  </div>
</template>

<script setup>
import { computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'
import MediaGrid from './MediaGrid.vue'

const store = useGalleryStore()
const route = useRoute()

const props = defineProps({
  uid: String,
  filename: String,
  favMode: Boolean,
})

const user = computed(() => {
  if (props.favMode) return { display: '收藏夹', screen: '' }
  return store.users.find(u => u.uid === props.uid) || store.currentUser
})

const mediaTotal = computed(() => {
  if (props.favMode) return Object.keys(store.favorites).length
  return store.mediaTotal
})

const mediaItems = computed(() => {
  if (props.favMode) {
    return Object.values(store.favorites).map(fav => ({
      f: fav.f, t: fav.t, ts: fav.ts, tid: fav.tid, uid: fav.uid
    }))
  }
  return store.currentMedia
})

function reloadMedia() {
  if (props.favMode) return
  if (props.uid) {
    store.loadMedia(props.uid, 0, 0, store.mediaFilter, store.mediaSort)
  }
}

onMounted(() => {
  if (props.favMode) {
    store.favView = true
  } else if (props.uid) {
    store.favView = false
    reloadMedia()
  }
})

watch(() => props.uid, (newUid) => {
  if (newUid) reloadMedia()
})

watch(() => [store.mediaFilter, store.mediaSort], () => {
  reloadMedia()
})
</script>
