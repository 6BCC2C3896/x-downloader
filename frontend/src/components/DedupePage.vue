<template>
  <div class="dedupe-page">
    <!-- Header -->
    <div class="dedupe-header">
      <div class="dedupe-title-row">
        <h2>去重审查</h2>
      </div>
      <!-- Setup panel: choose mode + threshold, then click Start -->
      <div class="dedupe-setup" v-if="!analyzed">
        <div class="dedupe-setup-row">
          <label class="dedupe-radio">
            <input type="radio" v-model="mode" value="exact">
            <span>精确重复 <small>(SHA-256 字节完全相同)</small></span>
          </label>
          <label class="dedupe-radio">
            <input type="radio" v-model="mode" value="near">
            <span>感知重复 <small>(dHash 视觉相似)</small></span>
          </label>
          <label class="dedupe-radio">
            <input type="radio" v-model="mode" value="semantic">
            <span>语义重复 <small>(CLIP 向量相似)</small></span>
          </label>
        </div>
        <div class="dedupe-setup-row" v-if="mode === 'near'">
          <label class="dedupe-threshold">
            汉明距离阈值:
            <input type="range" min="0" max="20" v-model.number="threshold">
            <span class="threshold-value">{{ threshold }}</span>
            <small>{{ threshold <= 3 ? '严格' : threshold <= 8 ? '适中' : '宽松' }}</small>
          </label>
        </div>
        <div class="dedupe-setup-row" v-if="mode === 'semantic'">
          <label class="dedupe-threshold">
            CLIP 相似度阈值:
            <input type="range" min="0.90" max="0.999" step="0.001" v-model.number="semanticThreshold">
            <span class="threshold-value">{{ semanticThreshold.toFixed(3) }}</span>
            <small>{{ semanticThreshold >= 0.97 ? '严格' : semanticThreshold >= 0.94 ? '适中' : '宽松' }}</small>
          </label>
        </div>
        <button class="dedupe-start-btn" @click="startAnalysis" :disabled="loading">
          <span v-if="loading"><div class="search-spinner"></div>分析中…</span>
          <span v-else>开始分析</span>
        </button>
      </div>
      <!-- Results summary bar -->
      <div class="dedupe-results-bar" v-if="analyzed && !loading">
        <span class="dedupe-mode-tag">
          {{ mode === 'exact' ? '精确重复' : mode === 'near' ? '感知重复' : '语义重复' }}
          <small v-if="mode === 'near'">(距离 ≤ {{ threshold }})</small>
          <small v-if="mode === 'semantic'">(相似度 ≥ {{ semanticThreshold.toFixed(3) }})</small>
        </span>
        <span v-if="groups.length > 0" class="dedupe-summary-text">
          {{ groups.length }} 组 · {{ totalMembers }} 张 · 默认删除 {{ totalMarked }} 张
        </span>
        <span v-else class="dedupe-summary-text">未检测到重复</span>
        <button class="dedupe-reset-btn" @click="resetAnalysis">重新分析</button>
      </div>
    </div>

    <!-- No data -->
    <div v-if="analyzed && !loading && groups.length === 0" class="dedupe-empty">
      <template v-if="mode === 'exact'">没有检测到精确重复</template>
      <template v-else-if="mode === 'near'">没有检测到感知重复，可尝试增大阈值</template>
      <template v-else>没有检测到语义重复，可尝试降低阈值或先计算 CLIP 向量</template>
    </div>

    <!-- Duplicate groups -->
    <div v-if="analyzed && !loading && groups.length > 0" class="dedupe-groups">
      <div v-for="(group, gi) in groups" :key="gi" class="dup-group">
        <div class="dup-group-header">
          <span class="dup-group-type">
            {{ mode === 'exact' ? '完全相同' : mode === 'near' ? '汉明距离 ' + (group.distance ?? '?') : '相似度 ' + (group.score ?? '?') }}
          </span>
          <span class="dup-group-count">{{ group.member_count }} 张</span>
          <span class="dup-group-reclaim">
            删除 {{ getDelCount(gi) }} 张 · 可回收 {{ fmtBytes(getDelSize(gi)) }}
          </span>
          <span class="dup-group-actions" v-if="group.members.length > 1">
            <button class="dup-quick-btn" @click="keepAll(gi)">全部保留</button>
            <button class="dup-quick-btn dup-quick-del" @click="deleteAll(gi)">全部删除</button>
          </span>
        </div>
        <div class="dup-group-grid">
          <div v-for="(m, mi) in group.members" :key="m.uid + m.f"
            class="dup-member"
            :class="{ 'del-mark': isMarkedDel(gi, mi), 'keep-mark': !isMarkedDel(gi, mi) }"
            @click="openLightbox(group, mi)">
            <div class="dup-member-thumb">
              <img :src="thumbPath(m)" loading="lazy" :alt="m.f">
              <div v-if="m.t === 'video'" class="play-ov"></div>
            </div>
            <div class="dup-member-info">
              <div class="dup-member-display" @click.stop="showUserDetail(m)">
                {{ m.display || m.screen || m.uid }}
              </div>
              <div class="dup-member-screen" v-if="m.screen && m.display !== m.screen">
                @{{ m.screen }}
              </div>
              <div class="dup-member-date">{{ formatDate(m.date) }}</div>
              <div class="dup-member-size">{{ fmtBytes(m.size) }}</div>
            </div>
            <div class="dup-member-badge" @click.stop="toggleMark(gi, mi)">
              <span v-if="!isMarkedDel(gi, mi)" class="badge-keep">
                ✓ 保留<span v-if="isAutoKeep(gi, mi)"> · 推荐</span>
              </span>
              <span v-else class="badge-del">✗ 删除</span>
            </div>
            <a v-if="m.tid && !store.isImportedItem(m)" class="dup-member-tweet"
              :href="'https://x.com/i/status/' + m.tid" target="_blank" rel="noopener"
              @click.stop>推文 &#8599;</a>
          </div>
        </div>
      </div>

      <!-- Bottom action bar -->
      <div class="dedupe-action-bar" v-if="totalMarked > 0">
        <span class="dedupe-marked-count">已选 {{ totalMarked }} 项待删 · {{ fmtBytes(totalMarkedSize) }}</span>
        <button class="dedupe-delete-btn" @click="deleteMarked">删除选中</button>
      </div>
    </div>

    <!-- User detail modal -->
    <Teleport to="body">
      <div v-if="userModal.open" class="user-modal-overlay" @click="closeUserModal">
        <div class="user-modal" @click.stop>
          <button class="user-modal-close" @click="closeUserModal">&#x2715;</button>
          <div v-if="userModal.loading" class="user-modal-loading">
            <div class="search-spinner"></div>加载中…
          </div>
          <div v-else-if="userModal.data">
            <div class="user-modal-header">
              <h3>{{ userModal.data.display || userModal.data.screen || userModal.data.uid }}</h3>
              <a v-if="userModal.data.screen"
                :href="'https://x.com/' + userModal.data.screen" target="_blank" rel="noopener"
                class="user-modal-link">@{{ userModal.data.screen }} &#8599;</a>
            </div>
            <div class="user-modal-stats">
              <span>{{ userModal.data.count }} 张媒体</span>
            </div>
            <div class="user-modal-grid" v-if="userModal.data.preview && userModal.data.preview.length">
              <div v-for="p in userModal.data.preview" :key="p.f"
                class="user-modal-thumb" @click="goToUser(userModal.data.uid, p.f)">
                <img :src="thumbPath({ uid: userModal.data.uid, f: p.f })" loading="lazy" :alt="p.f">
                <div v-if="p.t === 'video'" class="play-ov"></div>
              </div>
            </div>
            <button class="user-modal-go" @click="goToUser(userModal.data.uid)">查看全部媒体 →</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const router = useRouter()

const THUMB_BASE = '/thumb'

const mode = ref('exact')
const threshold = ref(5)
const semanticThreshold = ref(0.95)
const loading = ref(false)
const analyzed = ref(false)
const groups = ref([])
const marks = ref({})
const keepIdxMap = ref({})
const userModal = ref({ open: false, loading: false, data: null })

const totalMembers = computed(() =>
  groups.value.reduce((s, g) => s + g.member_count, 0)
)
const totalMarked = computed(() => {
  let n = 0
  for (const gi in marks.value) n += marks.value[gi].size
  return n
})
const totalMarkedSize = computed(() => {
  let total = 0
  for (const [gi, memberSet] of Object.entries(marks.value)) {
    const group = groups.value[parseInt(gi)]
    if (!group) continue
    for (const mi of memberSet) {
      const m = group.members[mi]
      if (m) total += m.size || 0
    }
  }
  return total
})

function thumbPath(m) {
  if (!m || !m.uid || !m.f) return ''
  return `${THUMB_BASE}/${encodeURIComponent(m.uid)}/${encodeURIComponent(m.f)}`
}

function fmtBytes(n) {
  if (!n || n <= 0) return '0 B'
  for (const u of ['B', 'KB', 'MB', 'GB']) {
    if (n < 1024) return `${n.toFixed(1)} ${u}`
    n /= 1024
  }
  return `${n.toFixed(1)} TB`
}

function formatDate(d) {
  if (!d) return ''
  return d.replace('T', ' ').substring(0, 16)
}

function isMarkedDel(gi, mi) {
  return marks.value[gi]?.has(mi) ?? false
}

function isAutoKeep(gi, mi) {
  return keepIdxMap.value[gi] === mi
}

function keepAll(gi) {
  marks.value[gi] = new Set()
  marks.value = { ...marks.value }
}

function deleteAll(gi) {
  const group = groups.value[gi]
  if (!group) return
  marks.value[gi] = new Set()
  for (let mi = 0; mi < group.members.length; mi++) {
    marks.value[gi].add(mi)
  }
  marks.value = { ...marks.value }
}

function getDelCount(gi) {
  return marks.value[gi]?.size || 0
}

function getDelSize(gi) {
  const group = groups.value[gi]
  if (!group) return 0
  let total = 0
  const delSet = marks.value[gi]
  if (!delSet) return 0
  for (const mi of delSet) {
    const m = group.members[mi]
    if (m) total += m.size || 0
  }
  return total
}

function toggleMark(gi, mi) {
  if (!marks.value[gi]) marks.value[gi] = new Set()
  if (marks.value[gi].has(mi)) {
    marks.value[gi].delete(mi)
  } else {
    marks.value[gi].add(mi)
  }
  marks.value = { ...marks.value }
}

function openLightbox(group, mi) {
  const files = group.members.map(m => ({ uid: m.uid, f: m.f, t: m.t, tid: m.tid }))
  store.lightbox = { open: true, files, index: mi }
}

async function startAnalysis() {
  loading.value = true
  analyzed.value = false
  groups.value = []
  marks.value = {}
  try {
    let url = '/api/dedupe/exact'
    if (mode.value === 'near') {
      url = `/api/dedupe/near?threshold=${threshold.value}`
    } else if (mode.value === 'semantic') {
      url = `/api/dedupe/semantic?threshold=${semanticThreshold.value}`
    }
    const res = await fetch(url)
    const data = await res.json()
    groups.value = data.groups || []
    marks.value = {}
    keepIdxMap.value = {}
    groups.value.forEach((g, gi) => {
      if (g.members.length > 1) {
        // Pick the "keep" member: if sizes differ, keep the largest;
        // if sizes are equal, keep the earliest (members are sorted by
        // downloaded_at ASC from the API, so the first one is oldest).
        let keepIdx = 0
        let bestSize = g.members[0].size || 0
        for (let mi = 1; mi < g.members.length; mi++) {
          const sz = g.members[mi].size || 0
          if (sz > bestSize) {
            bestSize = sz
            keepIdx = mi
          }
        }
        keepIdxMap.value[gi] = keepIdx
        // Mark all except keepIdx for deletion
        marks.value[gi] = new Set()
        for (let mi = 0; mi < g.members.length; mi++) {
          if (mi !== keepIdx) {
            marks.value[gi].add(mi)
          }
        }
      }
    })
  } catch {
    groups.value = []
  } finally {
    loading.value = false
    analyzed.value = true
  }
}

function resetAnalysis() {
  analyzed.value = false
  groups.value = []
  marks.value = {}
  keepIdxMap.value = {}
}

async function deleteMarked() {
  const items = []
  for (const [gi, memberSet] of Object.entries(marks.value)) {
    const group = groups.value[parseInt(gi)]
    if (!group) continue
    for (const mi of memberSet) {
      const m = group.members[mi]
      if (m) items.push({ uid: m.uid, filename: m.f })
    }
  }
  if (items.length === 0) return
  if (!confirm(`确认删除 ${items.length} 张重复图片？`)) return
  try {
    await fetch('/api/dedupe', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items }),
    })
    marks.value = {}
    groups.value = []
    analyzed.value = false
    await startAnalysis()
  } catch (e) {
    alert('删除失败: ' + e)
  }
}

async function showUserDetail(m) {
  userModal.value = { open: true, loading: true, data: null }
  try {
    const res = await fetch(`/api/media/${encodeURIComponent(m.uid)}?offset=0&limit=6`)
    const data = await res.json()
    userModal.value = {
      open: true, loading: false,
      data: {
        uid: m.uid, display: m.display, screen: m.screen,
        count: data.total || 0,
        preview: (data.items || []).map(it => ({ f: it.f, t: it.t })),
      },
    }
  } catch {
    userModal.value = {
      open: true, loading: false,
      data: { uid: m.uid, display: m.display, screen: m.screen, count: 0, preview: [] },
    }
  }
}

function closeUserModal() {
  userModal.value = { open: false, loading: false, data: null }
}

function goToUser(uid, filename) {
  closeUserModal()
  if (filename) {
    router.push(`/user/${encodeURIComponent(uid)}/${encodeURIComponent(filename)}`)
  } else {
    router.push(`/user/${encodeURIComponent(uid)}`)
  }
}
</script>

<style scoped>
.dedupe-page { padding: 0 24px 80px; max-width: 1400px; margin: 0 auto; }
.dedupe-header { padding: 12px 0; border-bottom: 1px solid var(--border); position: sticky; top: 52px; background: var(--bg-elev); backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px); z-index: 9; margin: 0 -24px; padding-left: 24px; padding-right: 24px; }
.dedupe-title-row { display: flex; align-items: center; gap: 16px; }
.dedupe-title-row h2 { font-size: 22px; font-weight: 700; letter-spacing: -.4px; margin: 0; }
.dedupe-setup { margin-top: 16px; display: flex; flex-direction: column; gap: 14px; }
.dedupe-setup-row { display: flex; align-items: center; gap: 20px; flex-wrap: wrap; }
.dedupe-radio { display: flex; align-items: center; gap: 6px; cursor: pointer; font-size: 14px; color: var(--fg); }
.dedupe-radio input[type="radio"] { accent-color: var(--accent); width: 16px; height: 16px; }
.dedupe-radio small { color: var(--fg-dim); font-size: 12px; }
.dedupe-threshold { display: flex; align-items: center; gap: 8px; font-size: 14px; color: var(--fg-muted); }
.dedupe-threshold input[type="range"] { width: 200px; accent-color: var(--accent); }
.threshold-value { font-weight: 700; color: var(--accent); min-width: 24px; text-align: center; }
.dedupe-threshold small { color: var(--fg-dim); font-size: 12px; }
.dedupe-start-btn { align-self: flex-start; background: linear-gradient(135deg, var(--accent), var(--accent-dim)); color: var(--bg); font-weight: 700; font-size: 14px; padding: 10px 28px; border: none; border-radius: 10px; cursor: pointer; transition: all .2s; display: inline-flex; align-items: center; gap: 8px; }
.dedupe-start-btn:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 4px 20px rgba(201,168,76,.3); }
.dedupe-start-btn:disabled { opacity: .6; cursor: wait; }
.dedupe-results-bar { margin-top: 12px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.dedupe-mode-tag { background: rgba(201,168,76,.1); border: 1px solid rgba(201,168,76,.2); color: var(--accent); font-size: 13px; font-weight: 600; padding: 4px 12px; border-radius: 8px; }
.dedupe-mode-tag small { font-weight: 400; opacity: .8; }
.dedupe-summary-text { color: var(--fg-muted); font-size: 14px; }
.dedupe-reset-btn { background: var(--bg-elev2); border: 1px solid var(--border-light); color: var(--fg-faint); font-size: 13px; padding: 5px 14px; border-radius: 8px; cursor: pointer; transition: all .2s; }
.dedupe-reset-btn:hover { background: var(--border-light); color: var(--fg); }
.dedupe-loading, .dedupe-empty { padding: 60px 20px; text-align: center; color: var(--fg-dim); font-size: 15px; }
.dedupe-groups { margin-top: 16px; }
.dup-group { margin-bottom: 32px; }
.dup-group-header { display: flex; align-items: center; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border-light); margin-bottom: 12px; }
.dup-group-type { font-weight: 600; font-size: 14px; color: var(--accent); }
.dup-group-count { color: var(--fg-dim); font-size: 13px; }
.dup-group-reclaim { color: #4A8C5C; font-size: 13px; margin-left: auto; }
.dup-group-actions { display: inline-flex; gap: 6px; }
.dup-quick-btn { background: var(--bg-elev2); border: 1px solid var(--border-light); color: var(--fg-faint); font-size: 12px; padding: 3px 10px; border-radius: 6px; cursor: pointer; transition: all .2s; }
.dup-quick-btn:hover { background: var(--border-light); color: var(--fg); }
.dup-quick-del:hover { background: rgba(196,53,53,.15); color: var(--danger, #C43535); border-color: rgba(196,53,53,.3); }
.dup-group-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; }
.dup-member { position: relative; background: var(--bg-elev); border: 2px solid var(--border-light); border-radius: 12px; overflow: hidden; cursor: pointer; transition: all .25s cubic-bezier(.4,0,.2,1); }
.dup-member:hover { border-color: var(--border-hover); transform: translateY(-2px); }
.dup-member.keep-mark { border-color: rgba(74, 140, 92, .3); }
.dup-member.del-mark { border-color: rgba(196, 53, 53, .3); opacity: .7; }
.dup-member-thumb { position: relative; aspect-ratio: 1; overflow: hidden; background: var(--thumb-bg); }
.dup-member-thumb img { width: 100%; height: 100%; object-fit: cover; }
.dup-member-info { padding: 8px 10px; }
.dup-member-display { font-size: 13px; font-weight: 600; color: var(--accent); cursor: pointer; }
.dup-member-display:hover { text-decoration: underline; }
.dup-member-screen { font-size: 12px; color: var(--fg-dim); }
.dup-member-date { font-size: 11px; color: var(--fg-dim); }
.dup-member-size { font-size: 11px; color: var(--fg-faint); }
.dup-member-badge { position: absolute; top: 8px; right: 8px; cursor: pointer; z-index: 2; }
.badge-keep { display: inline-block; background: rgba(74, 140, 92, .9); color: #fff; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; backdrop-filter: blur(4px); }
.badge-del { display: inline-block; background: rgba(196, 53, 53, .9); color: #fff; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; backdrop-filter: blur(4px); }
.dup-member-tweet { position: absolute; bottom: 8px; right: 8px; font-size: 11px; color: var(--accent); background: var(--glass); padding: 2px 6px; border-radius: 4px; text-decoration: none; z-index: 2; }
.dup-member-tweet:hover { background: rgba(201,168,76,.2); }
.dedupe-action-bar { position: fixed; bottom: 0; left: 0; right: 0; background: var(--glass-solid); backdrop-filter: blur(20px); border-top: 1px solid var(--border); padding: 12px 24px; display: flex; align-items: center; gap: 16px; z-index: 50; }
.dedupe-marked-count { color: var(--fg); font-size: 14px; }
.dedupe-delete-btn { margin-left: auto; background: linear-gradient(135deg, var(--danger), var(--danger-hover)); color: #fff; font-weight: 700; font-size: 14px; padding: 8px 24px; border: none; border-radius: 10px; cursor: pointer; transition: all .2s; }
.dedupe-delete-btn:hover { transform: translateY(-1px); box-shadow: 0 4px 20px rgba(196,53,53,.3); }
.user-modal-overlay { position: fixed; inset: 0; background: var(--overlay); z-index: 200; display: flex; align-items: center; justify-content: center; backdrop-filter: blur(8px); }
.user-modal { background: var(--bg-elev); border: 1px solid var(--border); border-radius: 16px; padding: 24px; max-width: 600px; width: calc(100vw - 32px); max-height: calc(100vh - 64px); overflow-y: auto; position: relative; }
.user-modal-close { position: absolute; top: 12px; right: 16px; background: none; border: none; color: var(--fg-dim); font-size: 18px; cursor: pointer; }
.user-modal-loading { padding: 40px; text-align: center; color: var(--fg-dim); }
.user-modal-header { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.user-modal-header h3 { font-size: 18px; font-weight: 700; margin: 0; color: var(--fg); }
.user-modal-link { font-size: 14px; color: var(--accent); text-decoration: none; }
.user-modal-stats { color: var(--fg-muted); font-size: 14px; margin-bottom: 16px; }
.user-modal-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(100px, 1fr)); gap: 6px; margin-bottom: 16px; }
.user-modal-thumb { position: relative; aspect-ratio: 1; border-radius: 8px; overflow: hidden; cursor: pointer; }
.user-modal-thumb img { width: 100%; height: 100%; object-fit: cover; }
.user-modal-go { background: rgba(201,168,76,.1); border: 1px solid rgba(201,168,76,.2); color: var(--accent); font-size: 14px; padding: 8px 20px; border-radius: 10px; cursor: pointer; }
.user-modal-go:hover { background: rgba(201,168,76,.2); }
</style>
