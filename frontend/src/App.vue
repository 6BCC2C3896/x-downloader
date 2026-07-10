<template>
  <PageLoading v-if="loading" />
  <TopBar />
  <router-view v-slot="{ Component }">
    <keep-alive :include="['UserCards']">
      <component :is="Component" />
    </keep-alive>
  </router-view>
  <ScrollToTop />
  <Toast />
  <ContextMenu />
  <SelectionBar />
  <DownloadPanel />
  <Lightbox />
  <KeyboardHints />
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useGalleryStore } from './stores/gallery'
import TopBar from './components/TopBar.vue'
import ScrollToTop from './components/ScrollToTop.vue'
import Toast from './components/Toast.vue'
import ContextMenu from './components/ContextMenu.vue'
import KeyboardHints from './components/KeyboardHints.vue'
import SelectionBar from './components/SelectionBar.vue'
import DownloadPanel from './components/DownloadPanel.vue'
import Lightbox from './components/Lightbox.vue'
import PageLoading from './components/PageLoading.vue'

const store = useGalleryStore()
const loading = ref(true)

onMounted(async () => {
  await store.init()
  setTimeout(() => { loading.value = false }, 300)
})
</script>
