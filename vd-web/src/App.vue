<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useToastStore } from '@/stores/toast'
import { useNavStore, pageLabel } from '@/stores/nav'
import { useAuthStore } from '@/stores/auth'
import { useNotifyStore } from '@/stores/notify'
import { useApprovalStore } from '@/stores/approval'
import { timeAgo } from '@/utils/time'
import NavTree from '@/components/NavTree.vue'

const route = useRoute()
const router = useRouter()
const toast = useToastStore()
const nav = useNavStore()
const auth = useAuthStore()
const notify = useNotifyStore()
const approvalStore = useApprovalStore()

/** 面包屑按目录树口径推导：一级 / 二级 / 三级 */
const crumbs = computed(() => {
  const r = route.name
  const pid = String(route.params.platformId ?? '')
  const projId = String(route.params.projectId ?? '')
  const subId = String(route.params.subId ?? '')
  if (r === 'dashboard') return [{ label: '车型看板' }, { label: '项目信息汇总' }]
  if (r === 'platform-page')
    return [
      { label: '平台开发' },
      { label: nav.names.platforms[pid] ?? '平台' },
      { label: pageLabel(String(route.params.pageKey ?? '')) },
    ]
  if (r === 'planning')
    return [{ label: '车型开发' }, { label: nav.names.projects[projId] ?? '项目' }, { label: '开发策划' }]
  if (r === 'target')
    return [{ label: '车型开发' }, { label: '目标定义' }, { label: nav.names.subs[subId] ?? '子项目' }]
  if (r === 'projects') return [{ label: '车型开发' }, { label: '项目列表' }]
  if (r === 'approvals') return [{ label: '协同' }, { label: '审批中心' }]
  return [{ label: 'VD' }]
})

/* ---------------------------------------------------------------- 用户切换 */
function onSwitchUser(e: Event) {
  const value = (e.target as HTMLSelectElement).value
  auth.setUser(value)
}

/* ---------------------------------------------------------------- 通知中心 */
const showNotify = ref(false)
const notifyRef = ref<HTMLElement | null>(null)

async function toggleNotify() {
  showNotify.value = !showNotify.value
  if (showNotify.value) await notify.load()
}

async function onNotifyClick(n: { id: string; link: string | null; read_at: string | null }) {
  try {
    await notify.markRead(n.id)
  } catch {
    /* 标记已读失败不挡跳转 */
  }
  if (n.link) {
    showNotify.value = false
    void router.push(n.link)
  }
}

async function markAllRead() {
  try {
    await notify.markAllRead()
  } catch {
    toast.push('标记已读失败', 'err')
  }
}

function onDocClick(e: MouseEvent) {
  if (!showNotify.value) return
  if (notifyRef.value && !notifyRef.value.contains(e.target as Node)) showNotify.value = false
}

const eventLabel = (t: string): string => {
  if (t === 'approval.submitted') return '待审批'
  if (t === 'approval.approved') return '已通过'
  if (t === 'approval.rejected') return '已驳回'
  if (t === 'approval.cancelled') return '已撤销'
  if (t === 'reminder') return '提醒'
  return '通知'
}

/* ---------------------------------------------------------------- 初始化与轮询 */
let timer = 0

async function refreshBadges() {
  await Promise.all([approvalStore.loadTodo(), notify.load()])
}

onMounted(async () => {
  document.addEventListener('click', onDocClick)
  await Promise.all([auth.loadUsers(), refreshBadges()])
  timer = window.setInterval(() => void refreshBadges(), 60000)
})

onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  if (timer) window.clearInterval(timer)
})

// 切用户：待审批 / 通知 / 权限都按新用户重新拉
watch(
  () => auth.userId,
  async () => {
    approvalStore.reset()
    notify.reset()
    await refreshBadges()
  },
)
</script>

<template>
  <header class="topbar">
    <div class="logo">VD<span>·</span>项目管理系统</div>
    <nav class="crumbs">
      <template v-for="(c, i) in crumbs" :key="i">
        <span v-if="i > 0">/</span>
        <span>{{ c.label }}</span>
      </template>
    </nav>
    <div class="spacer" />

    <router-link class="approval-chip" to="/approvals" title="进入审批中心">
      待我审批
      <span v-if="approvalStore.todoCount" class="badge warn">{{ approvalStore.todoCount }}</span>
      <span v-else class="badge gray">0</span>
    </router-link>

    <!-- 通知铃铛 -->
    <div ref="notifyRef" class="bell-wrap">
      <button class="bell-btn" title="通知中心" @click="toggleNotify">
        🔔
        <span v-if="notify.unread" class="bell-dot">{{ notify.unread > 99 ? '99+' : notify.unread }}</span>
      </button>
      <div v-if="showNotify" class="notif-panel" @click.stop>
        <div class="notif-head">
          <strong>通知</strong>
          <span v-if="notify.unread" class="small muted">{{ notify.unread }} 条未读</span>
          <div class="spacer" style="flex: 1" />
          <button class="btn sm" :disabled="!notify.unread" @click="markAllRead">全部已读</button>
        </div>
        <div class="notif-list">
          <div v-if="notify.loading && !notify.items.length" class="empty-state small">加载中…</div>
          <div v-else-if="!notify.items.length" class="empty-state small">暂无通知</div>
          <div
            v-for="n in notify.items"
            :key="n.id"
            class="notif-item"
            :class="{ unread: !n.read_at }"
            @click="onNotifyClick(n)"
          >
            <div class="hstack" style="gap: 6px">
              <span class="tag" :class="{ local: !n.read_at }">{{ eventLabel(n.event_type) }}</span>
              <strong class="small" style="flex: 1">{{ n.title }}</strong>
              <span class="small muted">{{ timeAgo(n.created_at) }}</span>
            </div>
            <div v-if="n.body" class="small muted notif-body">{{ n.body }}</div>
          </div>
        </div>
        <div class="notif-foot">
          <router-link class="small" to="/approvals" @click="showNotify = false">打开审批中心 →</router-link>
        </div>
      </div>
    </div>

    <router-link class="small" to="/projects">新建/管理项目</router-link>

    <label class="small muted hstack" style="gap: 6px" title="开发期假登录：请求头 X-User-Id 传工号">
      当前用户
      <select class="select user-select" :value="auth.userId" @change="onSwitchUser">
        <option v-for="u in auth.users" :key="u.id" :value="u.employee_no">
          {{ u.name }}（{{ u.employee_no }}）{{ u.is_admin ? ' · 管理员' : '' }}
        </option>
        <option v-if="!auth.users.length" :value="auth.userId">工号 {{ auth.userId }}</option>
      </select>
    </label>
  </header>

  <div class="shell">
    <NavTree />
    <main class="content">
      <router-view v-slot="{ Component }">
        <!-- 平台 8 个页面共用同一个路由组件，换页必须重挂，否则页面实例还停在上一页 -->
        <component :is="Component" :key="route.fullPath" />
      </router-view>
    </main>
  </div>

  <div class="toasts">
    <div v-for="t in toast.toasts" :key="t.id" class="toast" :class="t.kind">{{ t.text }}</div>
  </div>
</template>