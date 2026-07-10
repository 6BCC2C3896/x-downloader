<template>
  <Teleport to="body">
    <div id="dl-overlay" :class="{ open: store.dlOpen }" @click="store.toggleDlPanel()"></div>
    <div id="dl-panel" :class="{ open: store.dlOpen }">
      <div id="dl-header">
        <span id="dl-title">&#8681; 下载 / 更新</span>
        <button id="dl-close" @click="store.toggleDlPanel()">&#x2715;</button>
      </div>
      <div id="dl-tabs">
        <button class="dl-tab" :class="{ active: store.dlCmd === 'user' }"
          @click="store.dlCmd = 'user'">用户媒体</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'tweet' }"
          @click="store.dlCmd = 'tweet'">推文</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'likes' }"
          @click="store.dlCmd = 'likes'">喜欢</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'merge-db' }"
          @click="store.dlCmd = 'merge-db'">合并DB</button>
        <button class="dl-tab" :class="{ active: store.dlCmd === 'import-folder' }"
          @click="store.dlCmd = 'import-folder'">导入文件夹</button>
      </div>
      <div id="dl-form">
        <template v-if="store.dlCmd === 'user'">
          <div class="dl-field">
            <label>用户名</label>
            <input type="text" v-model="dlUsername" placeholder="@handle">
          </div>
          <div class="dl-field">
            <label>限制数量 (0=全部)</label>
            <input type="number" v-model.number="dlLimit" min="0">
          </div>
          <label class="dl-check-row">
            <input type="checkbox" v-model="dlFull"> 完整重新扫描 (--full)
          </label>
          <div class="dl-field">
            <label>媒体类型</label>
            <div class="dl-radio-row">
              <label><input type="radio" v-model="dlMediaType" value="all"> 全部</label>
              <label><input type="radio" v-model="dlMediaType" value="image"> 仅图片</label>
              <label><input type="radio" v-model="dlMediaType" value="video"> 仅视频</label>
            </div>
          </div>
        </template>
        <template v-else-if="store.dlCmd === 'tweet'">
          <div class="dl-field">
            <label>推文ID或URL（每行一个）</label>
            <textarea v-model="dlIds" placeholder="1234567890&#10;https://x.com/user/status/..."></textarea>
          </div>
          <div class="dl-field">
            <label>媒体类型</label>
            <div class="dl-radio-row">
              <label><input type="radio" v-model="dlMediaType" value="all"> 全部</label>
              <label><input type="radio" v-model="dlMediaType" value="image"> 仅图片</label>
              <label><input type="radio" v-model="dlMediaType" value="video"> 仅视频</label>
            </div>
          </div>
        </template>
        <template v-else-if="store.dlCmd === 'likes'">
          <div class="dl-field">
            <label>用户名（留空=从配置读取）</label>
            <input type="text" v-model="dlMe" placeholder="@handle (可选)">
          </div>
          <div class="dl-field">
            <label>限制数量 (0=全部)</label>
            <input type="number" v-model.number="dlLimit" min="0">
          </div>
          <label class="dl-check-row">
            <input type="checkbox" v-model="dlFull"> 完整重新扫描 (--full)
          </label>
          <div class="dl-field">
            <label>媒体类型</label>
            <div class="dl-radio-row">
              <label><input type="radio" v-model="dlMediaType" value="all"> 全部</label>
              <label><input type="radio" v-model="dlMediaType" value="image"> 仅图片</label>
              <label><input type="radio" v-model="dlMediaType" value="video"> 仅视频</label>
            </div>
          </div>
        </template>
        <template v-else-if="store.dlCmd === 'merge-db'">
          <div class="dl-field">
            <label>源DB文件路径</label>
            <input type="text" v-model="dlSrc" placeholder="/path/to/source.db">
          </div>
        </template>
        <template v-else-if="store.dlCmd === 'import-folder'">
          <div class="dl-field">
            <label>文件夹路径</label>
            <input type="text" v-model="dlFolder" placeholder="/path/to/media/folder">
          </div>
          <div class="dl-field">
            <label>目标用户</label>
            <div class="dl-radio-row">
              <label><input type="radio" v-model="dlImportUserMode" value="existing"> 已有用户</label>
              <label><input type="radio" v-model="dlImportUserMode" value="new"> 新建用户</label>
            </div>
          </div>
          <div class="dl-field" v-if="dlImportUserMode === 'existing'">
            <label>选择用户</label>
            <div class="user-select">
              <input
                type="text"
                v-model="userSearch"
                @focus="showUserDropdown = true"
                @blur="onUserBlur"
                placeholder="输入以搜索用户…"
              >
              <div v-if="showUserDropdown" class="user-dropdown">
                <div
                  v-for="u in filteredUsers"
                  :key="u.uid"
                  class="user-option"
                  :class="{ active: u.uid === dlImportUserId }"
                  @mousedown.prevent="selectUser(u)"
                >
                  <span class="user-option-name">{{ u.display }}{{ u.screen ? ' (@' + u.screen + ')' : '' }}</span>
                  <span class="user-option-count">{{ u.count }} 项</span>
                </div>
                <div v-if="!filteredUsers.length" class="user-option empty">无匹配用户</div>
              </div>
            </div>
          </div>
          <template v-else>
            <div class="dl-field">
              <label>显示名</label>
              <input type="text" v-model="dlImportDisplayName" placeholder="User Name">
            </div>
            <div class="dl-field">
              <label>@handle（可选）</label>
              <input type="text" v-model="dlImportScreenName" placeholder="handle">
            </div>
          </template>
        </template>
      </div>
      <div id="dl-actions">
        <button id="dl-start-btn" :disabled="store.dlRunning" @click="startTask">&#9654; 开始</button>
        <span id="dl-status">{{ statusText }}</span>
        <button v-if="store.dlExitCode === 0" id="dl-panel-refresh-btn"
          style="display:inline-flex;margin-left:auto" @click="location.reload()">&#8635; 刷新画廊</button>
      </div>
      <div id="dl-log-wrap">
        <div id="dl-log" ref="logRef">
          <div v-for="(line, i) in store.dlLog" :key="i" :class="line.cls">{{ line.text }}</div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, computed, watch, nextTick, onMounted } from 'vue'
import { useGalleryStore } from '../stores/gallery'

const store = useGalleryStore()
const logRef = ref(null)

const dlUsername = ref('')
const dlLimit = ref(0)
const dlFull = ref(false)
const dlMediaType = ref('all')
const dlIds = ref('')
const dlMe = ref('')
const dlSrc = ref('')

const dlFolder = ref('')
const dlImportUserMode = ref('existing')
const dlImportUserId = ref('')
const dlImportDisplayName = ref('')
const dlImportScreenName = ref('')
const users = ref([])
const userSearch = ref('')
const showUserDropdown = ref(false)
const usersLoading = ref(false)
let searchTimer = null

const selectedUserLabel = computed(() => {
  const u = users.value.find(u => u.uid === dlImportUserId.value)
  if (!u) return ''
  return `${u.display}${u.screen ? ' (@' + u.screen + ')' : ''}`
})

const filteredUsers = computed(() => users.value)

const statusText = computed(() => {
  if (store.dlRunning) return '⏳ 运行中…'
  if (store.dlExitCode === null) return '空闲'
  if (store.dlExitCode === 0) return '✅ 完成'
  return '❌ 失败 (' + store.dlExitCode + ')'
})

async function loadUsers() {
  await searchUsers('')
}

async function searchUsers(query) {
  if (usersLoading.value) return
  usersLoading.value = true
  try {
    const q = encodeURIComponent(query.trim())
    const res = await fetch(`/api/users?limit=500&include_empty=1&q=${q}`)
    if (!res.ok) return
    const data = await res.json()
    users.value = data.users || []
  } catch (e) {
    console.error('Failed to search users for import-folder', e)
  } finally {
    usersLoading.value = false
  }
}

function scheduleSearch() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchUsers(userSearch.value)
  }, 250)
}

function selectUser(u) {
  dlImportUserId.value = u.uid
  userSearch.value = `${u.display}${u.screen ? ' (@' + u.screen + ')' : ''}`
  showUserDropdown.value = false
}

function onUserBlur() {
  setTimeout(() => {
    showUserDropdown.value = false
    userSearch.value = selectedUserLabel.value
  }, 150)
}

function getArgs() {
  const args = { media_type: dlMediaType.value === 'all' ? '' : dlMediaType.value }
  if (store.dlCmd === 'user') {
    args.username = dlUsername.value
    args.limit = dlLimit.value || 0
    args.full = dlFull.value
  } else if (store.dlCmd === 'tweet') {
    args.ids = dlIds.value
  } else if (store.dlCmd === 'likes') {
    args.me = dlMe.value
    args.limit = dlLimit.value || 0
    args.full = dlFull.value
  } else if (store.dlCmd === 'merge-db') {
    args.src = dlSrc.value
  } else if (store.dlCmd === 'import-folder') {
    args.folder = dlFolder.value
    args.user_mode = dlImportUserMode.value
    if (args.user_mode === 'existing') {
      args.user_id = dlImportUserId.value
    } else {
      args.display_name = dlImportDisplayName.value
      args.screen_name = dlImportScreenName.value
    }
  }
  return args
}

function startTask() {
  store.dlStart(store.dlCmd, getArgs())
}

watch(userSearch, (val, oldVal) => {
  if (val !== oldVal) {
    scheduleSearch()
  }
})

watch(() => store.dlCmd, (cmd) => {
  if (cmd === 'import-folder') {
    loadUsers()
  }
})

watch(() => store.dlOpen, (open) => {
  if (open && store.dlCmd === 'import-folder') {
    loadUsers()
  }
})

watch(() => store.dlLog.length, async () => {
  await nextTick()
  if (logRef.value) {
    logRef.value.scrollTop = logRef.value.scrollHeight
  }
})

onMounted(() => {
  if (store.dlCmd === 'import-folder') {
    loadUsers()
  }
  if (dlImportUserId.value && !userSearch.value) {
    userSearch.value = selectedUserLabel.value
  }
})
</script>
