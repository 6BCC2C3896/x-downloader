<template>
  <div id="view-detail">
  <div class="detail-header">
    <img v-if="user?.avatar_url" class="detail-avatar" :src="user.avatar_url" alt="">
    <div class="detail-header-text">
      <div class="detail-name">{{ user?.display || '' }}</div>
      <div class="detail-meta" v-if="user">
        <a v-if="user.screen" class="handle-link" target="_blank" rel="noopener"
          :href="`https://x.com/${encodeURIComponent(user.screen)}`">@{{ user.screen }}</a>
        <span> · {{ mediaTotal }} 项</span>
        <span v-if="user.followers_count"> · 粉丝 {{ user.followers_count }}</span>
      </div>
      <div class="detail-bio" v-if="user?.bio">{{ user.bio }}</div>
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
        <button class="st" :class="{ active: store.layout === 'grid' }"
          @click="store.setLayout('grid')">网格</button>
        <button class="st" :class="{ active: store.layout === 'masonry' }"
          @click="store.setLayout('masonry')">瀑布</button>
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
    <template v-else-if="store.favView && store.favLayout === 'grouped'">
      <div v-for="grp in groupedFavorites" :key="grp.uid">
        <div class="fav-group-head">
          <span class="fav-group-name">{{ grp.display || grp.uid }}</span>
          <span class="fav-group-handle">
            <a v-if="grp.screen" target="_blank" rel="noopener"
              :href="`https://x.com/${encodeURIComponent(grp.screen)}`">@{{ grp.screen }}</a>
          </span>
          <span class="fav-group-count">{{ grp.items.length }} 项</span>
        </div>
        <MediaGrid :items="grp.items" />
      </div>
    </template>
    <MediaGrid v-else :items="mediaItems" :highlight="props.filename" :total="mediaTotal" />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'
import MediaGrid from './MediaGrid.vue'

const store = useGalleryStore()
const route = useRoute()
const fetchedUser = ref(null)

const props = defineProps({
  uid: String,
  filename: String,
  favMode: Boolean,
})

const user = computed(() => {
  if (props.favMode) return { display: '收藏夹', screen: '' }
  return store.users.find(u => u.uid === props.uid) || fetchedUser.value || store.currentUser.value || { display: props.uid, screen: '' }
})

const mediaTotal = computed(() => {
  if (props.favMode) return Object.keys(store.favorites).length
  return store.mediaTotal
})

const mediaItems = computed(() => {
  if (props.favMode) {
    return Object.values(store.favorites).map(fav => ({
      f: fav.f, t: fav.t, ts: fav.ts, tid: fav.tid, uid: fav.uid, ht: fav.ht
    }))
  }
  return store.currentMedia
})

const groupedFavorites = computed(() => {
  if (!props.favMode || store.favLayout !== 'grouped') return []
  const map = {}
  for (const fav of Object.values(store.favorites)) {
    const uid = fav.uid || 'unknown'
    if (!map[uid]) {
      const u = store.users.find(u => u.uid === uid)
      map[uid] = {
        uid,
        display: fav.display || u?.display || uid,
        screen: fav.screen || u?.screen || '',
        items: [],
      }
    }
    map[uid].items.push({ f: fav.f, t: fav.t, ts: fav.ts, tid: fav.tid, uid: fav.uid, ht: fav.ht })
  }
  return Object.values(map).sort((a, b) => b.items.length - a.items.length)
})

function reloadMedia() {
  if (props.favMode) return
  if (props.uid) {
    loadUserInfo(props.uid)
    store.loadMedia(props.uid, 0, 0, store.mediaFilter, store.mediaSort)
  }
}

async function loadUserInfo(uid) {
  const cached = store.users.find(u => u.uid === uid)
  if (cached) {
    store.currentUser.value = cached
    fetchedUser.value = null
    return
  }
  try {
    const res = await fetch(`/api/user/${encodeURIComponent(uid)}`)
    if (res.ok) {
      const data = await res.json()
      fetchedUser.value = data
      store.currentUser.value = data
    }
  } catch (e) {
    console.error('loadUserInfo failed:', e)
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

<style scoped>
.detail-header {
  display: flex;
  align-items: flex-start;
  gap: 14px;
}
.detail-avatar {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  object-fit: cover;
  flex-shrink: 0;
  margin-top: 4px;
}
.detail-header-text {
  flex: 1;
  min-width: 0;
}
.detail-bio {
  margin-top: 8px;
  color: #A9A093;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
