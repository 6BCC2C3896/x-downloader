<template>
  <ul id="ctx-menu" v-show="visible" :style="{ left: x + 'px', top: y + 'px' }">
    <li v-for="item in items" :key="item.label" :class="{ danger: item.danger }"
      @click="handleClick(item)">{{ item.label }}</li>
  </ul>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const visible = ref(false)
const x = ref(0)
const y = ref(0)
const items = ref([])
const callback = ref(null)

function show(event, menuItems, cb) {
  x.value = event.clientX
  y.value = event.clientY
  items.value = menuItems
  callback.value = cb
  visible.value = true
}

function handleClick(item) {
  if (callback.value) callback.value(item)
  visible.value = false
}

function hide() {
  visible.value = false
}

onMounted(() => {
  document.addEventListener('click', hide)
})
onUnmounted(() => {
  document.removeEventListener('click', hide)
})

defineExpose({ show })
</script>
