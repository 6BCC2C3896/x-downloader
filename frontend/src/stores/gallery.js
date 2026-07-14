import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export const useGalleryStore = defineStore('gallery', () => {
  // ── 用户列表 ──
  const users = ref([])
  const totalUsers = ref(0)
  const usersOffset = ref(0)
  const usersLimit = ref(50)
  const userSort = ref('name')
  const userQuery = ref('')
  const loadingUsers = ref(false)

  // ── 用户媒体 ──
  const currentUser = ref(null)
  const currentMedia = ref([])
  const mediaTotal = ref(0)
  const mediaOffset = ref(0)
  const mediaFilter = ref('all')
  const mediaSort = ref('default')
  const loadingMedia = ref(false)

  // ── Lightbox ──
  const lightbox = ref({ open: false, files: [], index: 0 })

  // ── 收藏夹 ──
  const favorites = ref(loadFavFromStorage())
  const favLayout = ref(loadFavLayout())
  const favView = ref(false)

  function loadFavFromStorage() {
    try { return JSON.parse(localStorage.getItem('xgallery_favorites_v1')) || {} }
    catch { return {} }
  }
  function loadFavLayout() {
    try { return localStorage.getItem('xgallery_fav_layout') === 'grouped' ? 'grouped' : 'flat' }
    catch { return 'flat' }
  }

  // ── 多选 ──
  const selMode = ref(false)
  const userSelMode = ref(false)
  const selected = ref({})
  const selectedCount = ref(0)

  // ── 布局 & 主题 ──
  const layout = ref('grid')
  const theme = ref('dark')

  function applyTheme() {
    document.body.dataset.theme = theme.value
  }

  async function loadSettings() {
    try {
      const res = await fetch('/api/settings')
      const data = await res.json()
      if (data.layout) layout.value = data.layout
      if (data.theme) theme.value = data.theme
    } catch {}
    applyTheme()
  }

  async function setLayout(v) {
    layout.value = v
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ layout: v })
      })
    } catch {}
  }

  async function setTheme(v) {
    theme.value = v
    applyTheme()
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ theme: v })
      })
    } catch {}
  }

  function toggleTheme() {
    setTheme(theme.value === 'dark' ? 'light' : 'dark')
  }

  // ── 搜索 ──
  const searchOpen = ref(false)
  const searchTab = ref('text')
  const searchResults = ref([])
  const searchLoading = ref(false)
  const searchQuery = ref('')
  const modelReady = ref(false)
  const modelLoading = ref(false)
  const modelStatus = ref('')

  // ── 下载面板 ──
  const dlOpen = ref(false)
  const dlCmd = ref('user')
  const dlRunning = ref(false)
  const dlExitCode = ref(null)
  const dlLog = ref([])

  // ── 去重 ──
  const dedupeTab = ref('exact')      // 'exact' | 'near' | 'semantic'
  const dedupeGroups = ref([])
  const dedupeStats = ref(null)
  const dedupeMode = ref('exact')       // backward compat alias
  const dedupeLoading = ref(false)
  const dedupeSelected = ref({})      // { 'uid\x00filename': true }

  // ── Toast ──
  const toast = ref({ show: false, type: 'pill', data: null })
  let toastTimer = null
  let toastCommit = null

  // ── 初始化 ──
  async function init() {
    await loadSettings()
    await loadFavorites()
    await loadUsers(0, usersLimit.value, userSort.value, userQuery.value)
  }

  // ── Actions ──

  function setUserSort(sort) {
    userSort.value = sort
    loadUsers(0, usersLimit.value, sort, userQuery.value)
  }

  function setUserQuery(q) {
    userQuery.value = q
    loadUsers(0, usersLimit.value, userSort.value, q)
  }

  async function loadUsers(offset, limit, sort, query) {
    loadingUsers.value = true
    try {
      const params = new URLSearchParams({
        offset: String(offset),
        limit: String(limit),
        sort: sort || 'name',
        q: query || '',
      })
      const res = await fetch(`/api/users?${params}`)
      const data = await res.json()
      if (data.users) {
        users.value = data.users
        totalUsers.value = data.total
        usersOffset.value = data.offset
      } else {
        users.value = data
        totalUsers.value = data.length
      }
    } catch (e) {
      console.error('loadUsers failed:', e)
    } finally {
      loadingUsers.value = false
    }
  }

  async function loadMoreUsers(offset, limit, sort, query) {
    loadingUsers.value = true
    try {
      const params = new URLSearchParams({
        offset: String(offset),
        limit: String(limit),
        sort: sort || 'name',
        q: query || '',
      })
      const res = await fetch(`/api/users?${params}`)
      const data = await res.json()
      if (data.users) {
        users.value = [...users.value, ...data.users]
        totalUsers.value = data.total
        usersOffset.value = data.offset + data.users.length
      }
    } catch (e) {
      console.error('loadMoreUsers failed:', e)
    } finally {
      loadingUsers.value = false
    }
  }

  async function loadMedia(uid, offset, limit, type, order) {
    loadingMedia.value = true
    try {
      const params = new URLSearchParams({
        offset: String(offset || 0),
        limit: String(limit || 2000),
        type: type || '',
        order: order || 'default',
      })
      const res = await fetch(`/api/media/${encodeURIComponent(uid)}?${params}`)
      const data = await res.json()
      let items = []
      if (data.items) {
        items = data.items
        mediaTotal.value = data.total
        mediaOffset.value = data.offset
      } else {
        items = data
        mediaTotal.value = data.length
      }
      currentMedia.value = items.map(item => ({ ...item, uid }))
    } catch (e) {
      console.error('loadMedia failed:', e)
    } finally {
      loadingMedia.value = false
    }
  }

  async function loadMoreLightboxMedia() {
    const lb = lightbox.value
    if (!lb.open || lb.loadingMore) return
    const total = lb.total || lb.files.length
    if (lb.files.length >= total) return
    const uid = lb.files[0]?.uid || currentUser.value?.uid
    if (!uid) return
    lightbox.value = { ...lb, loadingMore: true }
    try {
      const params = new URLSearchParams({
        offset: String(lb.files.length),
        limit: '1000',
        type: mediaFilter.value || '',
        order: mediaSort.value || 'default',
      })
      const res = await fetch(`/api/media/${encodeURIComponent(uid)}?${params}`)
      const data = await res.json()
      const newItems = (data.items || []).map(item => ({ ...item, uid }))
      lightbox.value = {
        ...lightbox.value,
        files: [...lightbox.value.files, ...newItems],
        loadingMore: false,
      }
    } catch (e) {
      console.error('loadMoreLightboxMedia failed:', e)
      lightbox.value = { ...lightbox.value, loadingMore: false }
    }
  }

  async function loadFavorites() {
    try {
      const res = await fetch('/api/favorites')
      const data = await res.json()
      if (data && typeof data === 'object') {
        favorites.value = data
        try { localStorage.setItem('xgallery_favorites_v1', JSON.stringify(data)) } catch {}
      }
    } catch {}
  }

  async function saveFavorites() {
    try { localStorage.setItem('xgallery_favorites_v1', JSON.stringify(favorites.value)) } catch {}
    try {
      await fetch('/api/favorites', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(favorites.value),
      })
    } catch {}
  }

  function favId(uid, f) {
    return (uid || '') + '\u0000' + f
  }

  function isFav(uid, f) {
    return !!favorites.value[favId(uid, f)]
  }

  function toggleFav(uid, item) {
    const id = favId(uid, item.f)
    if (isFav(uid, item.f)) {
      delete favorites.value[id]
    } else {
      favorites.value[id] = {
        uid, folder: '', screen: '', display: '',
        f: item.f, t: item.t, ts: item.ts || 0, tid: item.tid || '', ht: item.ht ? 1 : 0
      }
    }
    saveFavorites()
  }

  function setMediaFilter(f) {
    mediaFilter.value = f
  }

  function setMediaSort(s) {
    mediaSort.value = s
  }

  function setFavLayout(mode) {
    favLayout.value = mode
    try { localStorage.setItem('xgallery_fav_layout', mode) } catch {}
  }

  function toggleSelMode() {
    selMode.value = !selMode.value
    if (selMode.value) userSelMode.value = false
    clearSelected()
  }

  function toggleUserSelMode() {
    userSelMode.value = !userSelMode.value
    if (userSelMode.value) selMode.value = false
    clearSelected()
  }

  function toggleSelected(key) {
    if (selected.value[key]) {
      delete selected.value[key]
    } else {
      selected.value[key] = true
    }
    selectedCount.value = Object.keys(selected.value).length
  }

  function isSelected(key) {
    return !!selected.value[key]
  }

  function clearSelected() {
    selected.value = {}
    selectedCount.value = 0
  }

  function toggleDlPanel() {
    dlOpen.value = !dlOpen.value
    document.body.style.overflow = dlOpen.value ? 'hidden' : ''
  }

  async function warmupModel() {
    modelLoading.value = true
    modelStatus.value = ''
    try {
      const res = await fetch('/api/warmup-model')
      const data = await res.json()
      if (data.status === 'disabled') {
        modelStatus.value = 'disabled'
        modelReady.value = false
      } else if (data.status === 'not_installed') {
        modelStatus.value = 'not_installed'
        modelReady.value = false
      } else if (data.status === 'ready') {
        modelReady.value = true
        modelStatus.value = 'ready'
      } else {
        modelStatus.value = 'error'
      }
    } catch (e) {
      modelStatus.value = 'error'
      console.error('warmupModel failed:', e)
    } finally {
      modelLoading.value = false
    }
  }

  async function search(q) {
    if (!modelReady.value) return
    searchLoading.value = true
    searchQuery.value = q
    try {
      const res = await fetch(`/api/search?q=${encodeURIComponent(q)}&limit=100`)
      const data = await res.json()
      searchResults.value = data.items || []
    } catch {
      searchResults.value = []
    } finally {
      searchLoading.value = false
    }
  }

  async function searchImage(file) {
    if (!modelReady.value) return
    searchLoading.value = true
    try {
      const res = await fetch('/api/search-image?limit=100', {
        method: 'POST',
        headers: { 'Content-Type': file.type || 'application/octet-stream' },
        body: file,
      })
      const data = await res.json()
      searchResults.value = data.items || []
    } catch {
      searchResults.value = []
    } finally {
      searchLoading.value = false
    }
  }

  // ── Embedding computation (SSE progress) ──
  const embedProgress = ref('')
  const embedRunning = ref(false)

  function computeEmbeddings() {
    embedRunning.value = true
    embedProgress.value = '连接中…'
    const es = new EventSource('/api/compute-embeddings/stream')
    es.addEventListener('progress', (e) => {
      embedProgress.value = e.data
    })
    es.addEventListener('done', (e) => {
      const payload = JSON.parse(e.data || '{}')
      embedProgress.value = `完成，共计算 ${payload.computed || 0} 项`
      embedRunning.value = false
      es.close()
      // Re-warmup so search works with fresh embeddings
      warmupModel()
    })
    es.addEventListener('error', (e) => {
      const msg = e.data || '计算失败'
      embedProgress.value = '错误: ' + msg
      embedRunning.value = false
      es.close()
    })
    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) {
        embedRunning.value = false
      }
    }
  }

  async function dlStart(cmd, args) {
    dlRunning.value = true
    dlLog.value = []
    dlExitCode.value = null
    try {
      const res = await fetch('/api/task/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cmd, args }),
      })
      const data = await res.json()
      if (data.error) {
        dlLog.value.push({ text: '❌ ' + data.error, cls: 'dl-err' })
        dlRunning.value = false
        return
      }
      dlConnectStream()
    } catch (e) {
      dlLog.value.push({ text: '❌ 网络错误: ' + e, cls: 'dl-err' })
      dlRunning.value = false
    }
  }

  function dlConnectStream() {
    const es = new EventSource('/api/task/stream')
    es.onmessage = (e) => {
      dlLog.value.push({ text: stripAnsi(e.data), cls: '' })
    }
    es.addEventListener('done', (e) => {
      const payload = JSON.parse(e.data || '{}')
      dlExitCode.value = payload.exit
      if (payload.exit === 0) {
        dlLog.value.push({ text: '✅ 完成 (exit 0)', cls: 'dl-ok' })
      } else {
        dlLog.value.push({ text: '❌ 退出码: ' + payload.exit, cls: 'dl-err' })
      }
      dlRunning.value = false
      es.close()
    })
    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) {
        dlRunning.value = false
      }
    }
  }

  function stripAnsi(text) {
    return String(text)
      .replace(/\x1b\[[\x30-\x3f]*[\x20-\x2f]*[\x40-\x7e]/g, '')
      .replace(/\x1b[\x20-\x2f]*[\x40-\x5e\x60-\x7e]/g, '')
      .split('\n')
      .map(line => line.split('\r').pop().trim())
      .join('\n')
  }

  function _clearToastTimer() {
    if (toastTimer) { clearTimeout(toastTimer); toastTimer = null }
  }

  function showToast(type, data, duration = 0) {
    _clearToastTimer()
    toastCommit = data?.onCommit || null
    toast.value = { show: true, type, data }
    if (duration > 0) {
      toastTimer = setTimeout(() => {
        toastTimer = null
        const commit = toastCommit
        toastCommit = null
        if (commit) commit()
        hideToast()
      }, duration)
    }
  }

  function hideToast() {
    _clearToastTimer()
    toastCommit = null
    // Keep data during close animation so thumbnail doesn't disappear instantly
    toast.value = { ...toast.value, show: false }
    setTimeout(() => {
      if (!toast.value.show) {
        toast.value = { show: false, type: 'pill', data: null }
      }
    }, 350)
  }

  function confirmToast() {
    const onConfirm = toast.value.data?.onConfirm
    if (onConfirm) onConfirm()
    // onConfirm usually transitions to another toast; don't hide here.
  }

  function undoToast() {
    _clearToastTimer()
    const onUndo = toast.value.data?.onUndo
    toastCommit = null
    hideToast()
    if (onUndo) onUndo()
  }

  function showFavToast(thumb, label, msg) {
    showToast('pill', { thumb, label, msg }, 3000)
  }

  function deleteSelected() {
    const keys = Object.keys(selected.value)
    if (keys.length === 0) return

    const items = []
    const thumbs = []
    for (const key of keys) {
      const [uid, filename] = key.split('\u0000')
      if (!uid || !filename) continue
      items.push({ uid, filename })
      if (thumbs.length < 3) {
        thumbs.push({
          src: `/thumb/${encodeURIComponent(uid)}/${encodeURIComponent(filename)}`,
          f: filename,
        })
      }
    }
    if (items.length === 0) return

    showToast('card', {
      body: `删除选中的 ${items.length} 项？`,
      thumbs,
      onConfirm: () => {
        hideToast()
        const removedMedia = []
        for (let i = currentMedia.value.length - 1; i >= 0; i--) {
          const item = currentMedia.value[i]
          const key = (item.uid || '') + '\u0000' + item.f
          if (selected.value[key]) {
            removedMedia.push({ index: i, item })
            currentMedia.value.splice(i, 1)
          }
        }

        const removedFavs = []
        for (const key of Object.keys(selected.value)) {
          if (favorites.value[key]) {
            removedFavs.push({ key, item: favorites.value[key] })
            delete favorites.value[key]
          }
        }

        const deletedCount = removedMedia.length + removedFavs.length
        clearSelected()
        if (deletedCount > 0) {
          mediaTotal.value = Math.max(0, mediaTotal.value - removedMedia.length)
          saveFavorites()
        }

        const first = removedMedia[0]?.item || removedFavs[0]?.item
        showToast('pill', {
          label: '正在删除...',
          msg: '',
        })

        fetch('/api/dedupe', {
          method: 'DELETE',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ items }),
        }).then(res => {
          if (!res.ok) throw new Error()
          showToast('pill', {
            thumb: first
              ? `/thumb/${encodeURIComponent(first.uid || '')}/${encodeURIComponent(first.f)}`
              : '',
            label: `已删除 ${deletedCount} 项`,
            msg: '',
          }, 3000)
        }).catch(() => {
          for (const { index, item } of removedMedia.slice().reverse()) {
            currentMedia.value.splice(index, 0, item)
          }
          for (const { key, item } of removedFavs) {
            favorites.value[key] = item
          }
          if (deletedCount > 0) {
            mediaTotal.value += removedMedia.length
            saveFavorites()
          }
          alert('批量删除失败，请刷新页面')
        })
      },
    })
  }

  function deleteSelectedUsers() {
    const keys = Object.keys(selected.value)
    if (keys.length === 0) return

    const uids = keys.filter(uid => users.value.some(u => u.uid === uid))
    if (uids.length === 0) return

    showToast('card', {
      body: `删除选中的 ${uids.length} 个用户？`,
      onConfirm: () => {
        hideToast()
        const removedUsers = []
        for (let i = users.value.length - 1; i >= 0; i--) {
          const u = users.value[i]
          if (selected.value[u.uid]) {
            removedUsers.push({ index: i, user: u })
            users.value.splice(i, 1)
          }
        }
        totalUsers.value = Math.max(0, totalUsers.value - removedUsers.length)
        clearSelected()

        showToast('pill', {
          label: '正在删除...',
          msg: '',
        })

        Promise.all(
          removedUsers.map(({ user }) =>
            fetch(`/api/user/${encodeURIComponent(user.uid)}`, { method: 'DELETE' })
          )
        ).then(results => {
          if (results.some(r => !r.ok)) throw new Error()
          showToast('pill', {
            label: `已删除 ${removedUsers.length} 个用户`,
            msg: '',
          }, 3000)
        }).catch(() => {
          for (const { index, user } of removedUsers.slice().reverse()) {
            users.value.splice(index, 0, user)
          }
          totalUsers.value += removedUsers.length
          alert('删除用户失败，请刷新页面')
        })
      },
    })
  }

  // ── 去重 ──
  async function loadDedupeStats() {
    try {
      const res = await fetch('/api/dedupe/stats')
      const data = await res.json()
      dedupeStats.value = data
      return data
    } catch {
      return null
    }
  }

  async function loadDedupeGroups(type) {
    dedupeLoading.value = true
    try {
      const res = await fetch(`/api/dedupe/${type}`)
      const data = await res.json()
      dedupeGroups.value = data.groups || []
      dedupeStats.value = { ...dedupeStats.value,
        total_groups: data.total_groups,
        total_deletable: data.total_deletable,
        total_reclaimable: data.total_reclaimable,
      }
    } catch {
      dedupeGroups.value = []
    } finally {
      dedupeLoading.value = false
    }
  }

  async function deleteDedupeItems(items) {
    try {
      const res = await fetch('/api/dedupe', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items }),
      })
      const data = await res.json()
      return data.deleted || 0
    } catch {
      return 0
    }
  }

  function isImportedItem(item) {
    if (!item || !item.tid || !item.uid) return false
    return item.tid.startsWith(item.uid + '_import_')
  }

  return {
    users, totalUsers, usersOffset, usersLimit, userSort, userQuery, loadingUsers,
    currentUser, currentMedia, mediaTotal, mediaOffset, mediaFilter, mediaSort, loadingMedia,
    lightbox,
    favorites, favLayout, favView,
    selMode, userSelMode, selected, selectedCount,
    searchOpen, searchTab, searchResults, searchLoading, searchQuery, modelReady, modelLoading, modelStatus,
    embedProgress, embedRunning,
    dlOpen, dlCmd, dlRunning, dlExitCode, dlLog,
    dedupeStats, dedupeGroups, dedupeMode, dedupeLoading, dedupeSelected,
    layout, theme,
    toast,
    setUserSort, setUserQuery, loadUsers, loadMoreUsers, loadMedia, loadMoreLightboxMedia, loadFavorites, saveFavorites,
    init,
    favId, isFav, toggleFav,
    setMediaFilter, setMediaSort, setFavLayout,
    toggleSelMode, toggleUserSelMode, toggleSelected, isSelected, clearSelected, toggleDlPanel,
    warmupModel, search, searchImage,
    computeEmbeddings,
    dlStart, dlConnectStream,
    showToast, hideToast, confirmToast, undoToast, showFavToast,
    deleteSelected, deleteSelectedUsers,
    loadDedupeStats, loadDedupeGroups, deleteDedupeItems,
    setLayout, setTheme, toggleTheme,
    isImportedItem,
  }
})
