<template>
  <div class="topbar">
    <button class="back-btn" v-show="showBack" @click="$router.back()">&#8592; 返回</button>
    <h1>X Gallery</h1>
    <input v-if="isHome" type="search" class="search-box"
      placeholder="搜索用户…" :value="store.userQuery"
      @input="store.setUserQuery($event.target.value)">
    <span v-if="isHome" id="ust-wrap" style="display:flex;align-items:center;gap:6px;margin-left:8px">
      <span class="sort-divider">排序</span>
      <button class="st" :class="{ active: store.userSort === 'name' }"
        @click="store.setUserSort('name')">名称</button>
      <button class="st" :class="{ active: store.userSort === 'count' }"
        @click="store.setUserSort('count')">数量</button>
      <button class="st ust-recent" :class="{ active: store.userSort === 'recent' }"
        @click="store.setUserSort('recent')">最近</button>
      <span class="sort-divider">|</span>
      <button class="ft fav-nav" :class="{ active: store.favView }"
        @click="goFavorites">&#9829; 收藏夹<span id="fav-count" v-if="favCount">{{ favCount }}</span></button>
      <span class="sort-divider">|</span>
      <button class="ft" @click="store.toggleUserSelMode()">多选</button>
    </span>
    <button class="ft" @click="$router.push('/search')" title="高级搜索">高级搜索</button>
    <button class="ft" @click="$router.push('/dedupe')" title="重复检测">去重</button>
    <button class="ft" style="display:inline-flex" @click="store.toggleDlPanel()" title="下载/更新">&#8681; 更新</button>
    <button v-if="store.dlExitCode === 0" class="ft" @click="location.reload()" title="刷新画廊">&#8635; 刷新</button>
    <button class="ft" @click="store.toggleTheme()" title="切换主题">{{ store.theme === 'dark' ? '&#9728;' : '&#9790;' }}</button>
    <span class="meta" id="topbar-meta">{{ metaText }}</span>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'

const router = useRouter()
const route = useRoute()
const store = useGalleryStore()

const isHome = computed(() => route.name === 'home')
const showBack = computed(() => !isHome.value)
const favCount = computed(() => {
  const n = Object.keys(store.favorites).length
  return n || null
})
const metaText = computed(() => {
  if (store.favView) {
    const n = Object.keys(store.favorites).length
    return `${n} 项收藏`
  }
  if (isHome.value) {
    if (store.users.length > 0) return `${store.totalUsers} 用户 (${store.users.length} 已加载)`
    return '加载中…'
  }
  if (store.currentMedia.length > 0) return `${store.mediaTotal} 张图片`
  if (store.loadingMedia) return '加载中…'
  return ''
})

function goFavorites() {
  if (store.favView) {
    router.push('/')
  } else {
    router.push('/favorites')
  }
}
</script>
