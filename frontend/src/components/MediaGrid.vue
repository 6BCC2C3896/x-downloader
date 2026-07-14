<template>
  <div class="media-grid" :class="{ 'sel-mode': store.selMode, 'masonry': store.layout === 'masonry' }">
    <div v-for="item in items" :key="item.f" class="media-item"
      :id="'mi-' + item.f"
      :title="item.txt || ''"
      :class="{
        'sel-active': store.isSelected(itemKey(item)),
        'highlighted': highlight === item.f,
        'type-video': item.t === 'video'
      }"
      @click="handleClick(item)"
      @contextmenu.prevent="showCtx($event, item)">
      <div class="fav-heart" :class="{ on: store.isFav(item.uid, item.f), 'heart-bounce': bouncingFav === item.f }"
        @click.stop="onFavClick(item, $event)">♥</div>
      <div class="sel-check">
        <span v-if="store.isSelected(itemKey(item))">✓</span>
      </div>
      <img v-if="item.t === 'image' || item.ht" :src="thumbPath(item)" loading="lazy" :alt="item.f">
      <video v-else :src="thumbPath(item)" muted preload="none"></video>
      <div v-if="item.t === 'video'" class="play-ov"></div>
      <span v-if="item.ts" class="media-item-date">{{ fmtDate(item.ts) }}</span>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'

const props = defineProps({
  items: { type: Array, default: () => [] },
  highlight: String,
  total: { type: Number, default: 0 },
})

const store = useGalleryStore()
const router = useRouter()
const bouncingFav = ref(null)

const MEDIA_BASE = '/media'
const THUMB_BASE = '/thumb'

function itemKey(item) {
  return (item.uid || '') + '\u0000' + item.f
}

function thumbPath(item) {
  const uid = item.uid || ''
  return `${THUMB_BASE}/${encodeURIComponent(uid)}/${encodeURIComponent(item.f)}`
}

function mediaPath(item) {
  const uid = item.uid || ''
  return `${MEDIA_BASE}/${encodeURIComponent(uid)}/${encodeURIComponent(item.f)}`
}

function fmtDate(ts) {
  const d = new Date(ts)
  return d.getFullYear() + '-' +
    String(d.getMonth() + 1).padStart(2, '0') + '-' +
    String(d.getDate()).padStart(2, '0')
}

function handleClick(item) {
  if (store.selMode) {
    store.toggleSelected(itemKey(item))
    return
  }
  openLightbox(item)
}

function onFavClick(item) {
  const wasFav = store.isFav(item.uid, item.f)
  store.toggleFav(item.uid, item)
  const isFav = !wasFav
  bouncingFav.value = item.f
  store.showFavToast(
    thumbPath(item),
    isFav ? '❤️ 已收藏' : '🩶 已取消收藏',
    item.f
  )
  setTimeout(() => { bouncingFav.value = null }, 400)
}

function openLightbox(item) {
  const idx = props.items.findIndex(i => i.f === item.f)
  store.lightbox = { open: true, files: props.items, index: idx >= 0 ? idx : 0, total: props.total || props.items.length }
}

function showCtx(e, item) {
  const isFav = store.isFav(item.uid, item.f)
  const items = [
    ...(store.isImportedItem(item) ? [] : [{ label: '查看推文', action: 'tweet' }]),
    { label: '查看用户', action: 'user' },
    { label: isFav ? '取消收藏' : '收藏', action: 'fav' },
    { label: '复制链接', action: 'copy' },
    { label: '删除', action: 'delete', danger: true },
  ]
  const ctxMenu = document.getElementById('ctx-menu')
  if (!ctxMenu) return
  ctxMenu.innerHTML = ''
  items.forEach(menuItem => {
    const li = document.createElement('li')
    li.textContent = menuItem.label
    if (menuItem.danger) li.classList.add('danger')
   li.addEventListener('click', () => {
       ctxMenu.style.display = 'none'
       if (menuItem.action === 'fav') {
         const wasFav = store.isFav(item.uid, item.f)
         store.toggleFav(item.uid, item)
         const isFav = !wasFav
         store.showFavToast(
           thumbPath(item),
           isFav ? '❤️ 已收藏' : '🩶 已取消收藏',
           item.f
         )
        } else if (menuItem.action === 'tweet' && item.tid) {
          window.open(`https://x.com/i/status/${item.tid}`, '_blank')
        } else if (menuItem.action === 'user') {
          router.push(`/user/${encodeURIComponent(item.uid)}/${encodeURIComponent(item.f)}`)
        } else if (menuItem.action === 'copy') {
         navigator.clipboard.writeText(mediaPath(item))
        } else if (menuItem.action === 'delete') {
          const uid = item.uid
          store.showToast('card', {
            body: `删除此${item.t === 'video' ? '视频' : '图片'}？`,
            thumbs: [{ src: thumbPath(item) }],
            onConfirm: () => {
              store.hideToast()
              const idx = store.currentMedia.findIndex(i => i.f === item.f)
              const removed = idx >= 0 ? store.currentMedia.splice(idx, 1)[0] : null
              if (removed) store.mediaTotal = Math.max(0, store.mediaTotal - 1)
              fetch(`/api/media/${encodeURIComponent(uid)}/${encodeURIComponent(item.f)}`, {
                method: 'DELETE',
              }).then(res => {
                if (!res.ok) throw new Error()
                store.showToast('pill', {
                  thumb: thumbPath(item),
                  label: '已删除',
                  msg: item.f,
                }, 3000)
              }).catch(() => {
                if (removed && idx >= 0) {
                  store.currentMedia.splice(idx, 0, removed)
                  store.mediaTotal += 1
                }
                alert('删除失败，请刷新页面')
              })
            },
          })
        }
     })
    ctxMenu.appendChild(li)
  })
  ctxMenu.style.display = 'block'
  ctxMenu.style.left = e.clientX + 'px'
  ctxMenu.style.top = e.clientY + 'px'
  const closeCtx = (ev) => {
    if (!ctxMenu.contains(ev.target)) {
      ctxMenu.style.display = 'none'
      document.removeEventListener('click', closeCtx)
    }
  }
  setTimeout(() => document.addEventListener('click', closeCtx), 0)
}

async function scrollToHighlight() {
  if (!props.highlight) return
  await nextTick()
  const el = document.getElementById('mi-' + props.highlight)
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
}

onMounted(scrollToHighlight)
watch(() => props.highlight, scrollToHighlight)
</script>
