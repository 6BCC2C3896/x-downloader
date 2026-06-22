<template>
  <div class="kbd-hint" :class="{ show: visible }">
    <span><kbd>&#8592;</kbd> <kbd>&#8594;</kbd> 翻页</span>
    <span><kbd>Esc</kbd> 关闭</span>
    <span><kbd>F</kbd> 收藏</span>
    <span><kbd>/</kbd> 搜索</span>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'

const visible = ref(false)
let timer = null

function showHints() {
  visible.value = true
  clearTimeout(timer)
  timer = setTimeout(() => { visible.value = false }, 3000)
}

onMounted(() => {
  document.addEventListener('keydown', (e) => {
    if (e.key === '?' && !e.ctrlKey && !e.metaKey) {
      showHints()
    }
  })
})
onUnmounted(() => clearTimeout(timer))
</script>
