<template>
  <div id="sel-bar" :class="{ active: (store.selMode || store.userSelMode) && store.selectedCount > 0 }">
    <span id="sel-count">已选 {{ store.selectedCount }} 项</span>
    <button id="sel-del-btn" :disabled="store.selectedCount === 0"
      @click="store.userSelMode ? store.deleteSelectedUsers() : store.deleteSelected()">{{ store.userSelMode ? '删除选中用户' : '删除选中' }}</button>
  </div>
</template>

<script setup>
import { useGalleryStore } from '../stores/gallery'
const store = useGalleryStore()
</script>
