<template>
  <div id="view-cards" :class="{ 'user-sel-mode': store.userSelMode }" ref="scrollHost">
    <div class="cards-grid" v-if="store.loadingUsers && store.users.length === 0">
      <div v-for="i in 6" :key="i" class="skeleton-card">
        <div class="sk-thumbs"></div>
        <div class="sk-info">
          <div style="flex:1">
            <div class="sk-name"></div>
            <div class="sk-handle"></div>
          </div>
          <div class="sk-badge"></div>
        </div>
      </div>
    </div>
    <div class="cards-grid" v-else>
      <div v-for="u in store.users" :key="u.uid" class="card"
        :class="{ 'card-selected': store.isSelected(u.uid) }"
        @click="goUser(u)"
        @contextmenu.prevent="showCtx($event, u)">
        <div class="card-sel-check">
          <span v-if="store.isSelected(u.uid)">✓</span>
        </div>
        <div class="card-thumbs">
          <img v-for="p in (u.preview || []).slice(0, 3)" :key="p.f"
            :src="thumbPath(u, p)" class="thumb-img" loading="lazy">
        </div>
        <div class="card-info">
          <img v-if="u.avatar_url" class="card-avatar" :src="u.avatar_url" alt="" loading="lazy">
          <div class="card-info-text">
            <div class="card-name">{{ u.display }}</div>
            <div class="card-handle" v-if="u.screen">@{{ u.screen }}</div>
          </div>
          <div class="card-count" :title="u.bio">{{ u.count }}</div>
        </div>
      </div>
    </div>
    <div v-if="store.loadingUsers && store.users.length > 0"
      style="text-align:center;padding:20px;color:#7A7164;font-size:13px">
      加载中…
    </div>
    <div v-else-if="!hasMore && store.users.length > 0"
      style="text-align:center;padding:20px;color:#4A4035;font-size:12px">
      — 已加载全部 {{ store.totalUsers }} 个用户 —
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onActivated, onDeactivated, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'

defineOptions({ name: 'UserCards' })

const store = useGalleryStore()
const router = useRouter()
const scrollHost = ref(null)
const savedScroll = ref(0)

const THUMB_BASE = '/thumb'
const PAGE_SIZE = 50

const hasMore = computed(() => store.users.length < store.totalUsers)

function thumbPath(u, p) {
  return `${THUMB_BASE}/${encodeURIComponent(u.uid)}/${encodeURIComponent(p.f)}`
}

function goUser(u) {
  if (store.userSelMode) {
    store.toggleSelected(u.uid)
    return
  }
  router.push(`/user/${encodeURIComponent(u.uid)}`)
}

function showCtx(e, u) {
  const items = [
    { label: '查看用户', action: 'user' },
    { label: '删除用户', action: 'delete', danger: true },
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
      if (menuItem.action === 'user') {
        router.push(`/user/${encodeURIComponent(u.uid)}`)
      } else if (menuItem.action === 'delete') {
        const uid = u.uid
        const displayName = u.display + (u.screen ? ' (@' + u.screen + ')' : '')
        store.showToast('card', {
          body: `删除用户 ${displayName}？`,
          onConfirm: () => {
            store.hideToast()
            const idx = store.users.findIndex(x => x.uid === uid)
            const removed = idx >= 0 ? store.users.splice(idx, 1)[0] : null
            if (removed) store.totalUsers = Math.max(0, store.totalUsers - 1)
            fetch(`/api/user/${encodeURIComponent(uid)}`, {
              method: 'DELETE',
            }).then(res => {
              if (!res.ok) throw new Error()
              store.showToast('pill', {
                label: '已删除用户',
                msg: u.display,
              }, 3000)
            }).catch(() => {
              if (removed && idx >= 0) {
                store.users.splice(idx, 0, removed)
                store.totalUsers += 1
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

function onScroll() {
  if (store.loadingUsers || !hasMore.value) return
  const el = scrollHost.value || document.documentElement
  const scrollTop = document.documentElement.scrollTop || document.body.scrollTop
  const scrollHeight = document.documentElement.scrollHeight
  const clientHeight = document.documentElement.clientHeight
  if (scrollTop + clientHeight >= scrollHeight - 300) {
    loadMore()
  }
}

function loadMore() {
  const nextOffset = store.users.length
  store.loadMoreUsers(nextOffset, PAGE_SIZE, store.userSort, store.userQuery)
}

onMounted(() => {
  if (store.users.length === 0) {
    store.loadUsers(0, PAGE_SIZE, store.userSort, store.userQuery)
  }
})

onActivated(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  nextTick(() => {
    window.scrollTo(0, savedScroll.value)
  })
})

onDeactivated(() => {
  window.removeEventListener('scroll', onScroll)
  savedScroll.value = window.scrollY
})
</script>

<style scoped>
.card-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  margin-right: 10px;
  object-fit: cover;
  flex-shrink: 0;
}
</style>
