<template>
  <div id="page-loading" :class="{ 'fade-out': fading }">
    <div class="pl-spinner"></div>
    <span class="pl-text">正在加载…</span>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
const fading = ref(false)
onMounted(() => {
  setTimeout(() => { fading.value = true }, 200)
})
</script>
