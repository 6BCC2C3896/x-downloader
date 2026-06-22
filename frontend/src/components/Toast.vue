<template>
  <div id="toast" :class="{ 'toast-in': store.toast.show }">
    <div id="toast-box">
      <div id="toast-card" v-if="store.toast.type === 'card'" style="display:flex;flex-direction:column">
        <div id="toast-card-thumb" :class="thumbClass">
          <img v-for="(m, i) in thumbItems" :key="i" :src="m.src" :alt="m.f">
        </div>
        <div id="toast-card-body">{{ store.toast.data?.body }}</div>
        <div id="toast-card-btns">
          <button id="toast-cancel-btn" @click="store.hideToast()">取消</button>
          <button id="toast-delete-btn" @click="store.confirmToast()">删除</button>
        </div>
      </div>
      <div id="toast-pill" v-else-if="store.toast.type === 'pill'" style="display:flex;align-items:center;gap:12px;padding:10px 14px 10px 10px;overflow:hidden;position:relative">
        <div id="toast-thumb"><img :src="pillThumb" :alt="pillMsg"></div>
        <div id="toast-body">
          <span id="toast-label">{{ store.toast.data?.label }}</span>
          <span id="toast-msg">{{ pillMsg }}</span>
        </div>
        <button v-if="store.toast.data?.undo" id="toast-undo" @click="store.undoToast()">撤销</button>
        <div id="toast-track"><div id="toast-bar" ref="barRef"></div></div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch, nextTick } from 'vue'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const barRef = ref(null)

const thumbItems = computed(() => store.toast.data?.thumbs || [])
const thumbClass = computed(() => {
  const n = thumbItems.value.length
  if (n === 1) return 'single'
  if (n === 3) return 'three'
  return ''
})
const pillThumb = computed(() => store.toast.data?.thumb || '')
const pillMsg = computed(() => store.toast.data?.msg || '')

watch(() => store.toast.show, async (show) => {
  if (show && barRef.value) {
    await nextTick()
    barRef.value.style.transition = 'none'
    barRef.value.style.transform = 'scaleX(1)'
    await nextTick()
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        if (barRef.value) {
          const duration = store.toast.data?.undo ? 5000 : 3000
          barRef.value.style.transition = `transform ${duration}ms linear`
          barRef.value.style.transform = 'scaleX(0)'
        }
      })
    })
  }
})
</script>
