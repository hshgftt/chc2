<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '@/api/client'
import type { Approval } from '@/api/types'
import { useApprovalStore } from '@/stores/approval'
import { useNotifyStore } from '@/stores/notify'
import { useToast } from '@/composables/useToast'
import { fmtDateTime } from '@/utils/time'

/**
 * 审批中心：待我审批 / 我提交的 / 全部审批单。
 * 不占一级目录（目录树仍只有 车型看板 / 平台开发 / 车型开发），从页头「待我审批」徽标进入。
 */
const router = useRouter()
const store = useApprovalStore()
const notify = useNotifyStore()
const toast = useToast()

type Tab = 'todo' | 'mine' | 'all'
const tab = ref<Tab>('todo')
const statusFilter = ref('')
const loading = ref(false)

const rows = computed<Approval[]>(() => (tab.value === 'todo' ? store.todo : tab.value === 'mine' ? store.mine : store.all))

const tabs: Array<{ key: Tab; label: string }> = [
  { key: 'todo', label: '待我审批' },
  { key: 'mine', label: '我提交的' },
  { key: 'all', label: '全部审批单' },
]

async function reload() {
  loading.value = true
  try {
    if (tab.value === 'todo') await store.loadTodo()
    else if (tab.value === 'mine') await store.loadMine()
    else await store.loadAll(statusFilter.value)
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '加载失败', 'err')
  } finally {
    loading.value = false
  }
}

async function switchTab(next: Tab) {
  tab.value = next
  await reload()
}

const statusClass = (s: string) => (s === 'pending' ? 'warn' : s === 'approved' ? 'ok' : s === 'rejected' ? 'bad' : 'gray')

const scopeLink = (a: Approval): string | null => {
  if (a.scope_type === 'project') return `/p/${a.scope_id}/planning`
  if (a.scope_type === 'sub_project') return `/s/${a.scope_id}/target`
  if (a.scope_type === 'platform') return `/platform/${a.scope_id}/platform-target`
  return null
}

function open(a: Approval) {
  const link = scopeLink(a)
  if (link) void router.push(link)
}

/* ---------------------------------------------------------------- 审批动作 */
const modal = ref<{ kind: 'approve' | 'reject'; approval: Approval } | null>(null)
const comment = ref('')
const busy = ref(false)

function openModal(kind: 'approve' | 'reject', a: Approval) {
  comment.value = ''
  modal.value = { kind, approval: a }
}

async function confirm() {
  if (!modal.value) return
  const { kind, approval } = modal.value
  if (kind === 'reject' && !comment.value.trim()) {
    toast.push('驳回必须填写意见', 'err')
    return
  }
  busy.value = true
  try {
    if (kind === 'approve') {
      const res = await store.approve(approval.id, comment.value)
      const next = res.next_draft ? `，已自动开 V${res.next_draft.rev_no} 草稿` : ''
      toast.push(`已通过并发布 V${res.revision.rev_no}${next}`)
    } else {
      await store.reject(approval.id, comment.value.trim())
      toast.push('已驳回，版本退回草稿')
    }
    modal.value = null
    await reload()
    await Promise.all([store.loadTodo(), notify.load()])
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '操作失败', 'err')
  } finally {
    busy.value = false
  }
}

const time = (s: string | null) => fmtDateTime(s)

onMounted(async () => {
  await reload()
  await Promise.all([store.loadMine(), store.loadAll()])
})
</script>

<template>
  <section class="page">
    <div class="page-head">
      <h1>审批中心</h1>
      <span class="small muted">升版走「提交审批 → 审批通过发布」；提交人不能审批自己的提交，管理员可直接发布</span>
    </div>

    <div class="card">
      <div class="hstack wrap" style="gap: 10px">
        <button
          v-for="t in tabs"
          :key="t.key"
          class="btn sm"
          :class="{ primary: tab === t.key }"
          @click="switchTab(t.key)"
        >
          {{ t.label }}
          <span v-if="t.key === 'todo' && store.todoCount" class="badge warn" style="height: 18px">{{ store.todoCount }}</span>
        </button>
        <template v-if="tab === 'all'">
          <div class="spacer" style="flex: 1" />
          <select v-model="statusFilter" style="width: 140px; height: 28px" @change="reload">
            <option value="">全部状态</option>
            <option value="pending">待审批</option>
            <option value="approved">已通过</option>
            <option value="rejected">已驳回</option>
            <option value="cancelled">已撤销</option>
          </select>
        </template>
        <div class="spacer" style="flex: 1" />
        <button class="btn sm" :disabled="loading" @click="reload">刷新</button>
      </div>
    </div>

    <div v-if="loading" class="card">加载中…</div>

    <div v-else class="card flush">
      <div class="table-wrap">
        <table class="grid">
          <thead>
            <tr>
              <th>作用域</th>
              <th>版本</th>
              <th style="min-width: 180px">升版原因</th>
              <th>提交人 / 时间</th>
              <th>状态</th>
              <th>审批人 / 时间 / 意见</th>
              <th style="width: 200px">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in rows" :key="a.id">
              <td>
                <span class="tag">{{ a.scope_label }}</span>
              </td>
              <td>V{{ a.rev_no ?? '—' }}</td>
              <td class="small" style="white-space: normal">{{ a.reason || '—' }}</td>
              <td class="small">
                {{ a.submitted_by_name ?? '—' }}
                <div class="muted" style="font-size: 11.5px">{{ time(a.submitted_at) }}</div>
              </td>
              <td>
                <span class="badge" :class="statusClass(a.status)">{{ a.status_label }}</span>
              </td>
              <td class="small" style="white-space: normal">
                <template v-if="a.decided_by_name">
                  {{ a.decided_by_name }}
                  <span class="muted" style="font-size: 11.5px"> · {{ time(a.decided_at) }}</span>
                  <div v-if="a.decision_comment" class="muted">意见：{{ a.decision_comment }}</div>
                </template>
                <span v-else class="muted">—</span>
              </td>
              <td>
                <div class="hstack" style="gap: 6px">
                  <template v-if="a.status === 'pending' && a.can_decide">
                    <button class="btn sm primary" @click="openModal('approve', a)">通过</button>
                    <button class="btn sm danger" @click="openModal('reject', a)">驳回</button>
                  </template>
                  <button v-if="scopeLink(a)" class="btn sm" @click="open(a)">查看页面</button>
                </div>
              </td>
            </tr>
            <tr v-if="!rows.length">
              <td colspan="7" class="muted small" style="text-align: center; padding: 26px">
                {{ tab === 'todo' ? '没有待你审批的版本' : '暂无审批单' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="modal" class="mask" @click.self="modal = null">
      <div class="modal" style="max-width: 460px">
        <div class="modal-head">
          {{ modal.kind === 'approve' ? '审批通过' : '驳回' }}：{{ modal.approval.scope_label }} V{{ modal.approval.rev_no }}
        </div>
        <div class="modal-body">
          <p class="small muted" style="margin-top: 0">
            {{
              modal.kind === 'approve'
                ? '通过后该版本立即发布、内容冻结，并自动克隆出下一版草稿。'
                : '驳回后版本退回草稿，提交人可以继续修改后重新提交。'
            }}
          </p>
          <div class="field">
            <label>{{ modal.kind === 'approve' ? '审批意见（可选）' : '驳回意见（必填）' }}</label>
            <textarea v-model="comment" class="textarea" />
          </div>
        </div>
        <div class="modal-foot">
          <button class="btn" @click="modal = null">取消</button>
          <button class="btn primary" :disabled="busy" @click="confirm">
            {{ modal.kind === 'approve' ? '确认通过' : '确认驳回' }}
          </button>
        </div>
      </div>
    </div>
  </section>
</template>