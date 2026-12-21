<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { PageContext } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'
import { ApiError } from '@/api/client'
import type { Revision } from '@/api/types'
import { useMetaStore } from '@/stores/meta'
import { useAuthStore } from '@/stores/auth'
import { useApprovalStore } from '@/stores/approval'
import { fmtDateTime } from '@/utils/time'
import ApprovalBar from './ApprovalBar.vue'

/**
 * 页面级版本 / 审批条：把 ApprovalBar 接到 pageView 的 PageContext 上，
 * 并负责（1）目标定义页的「引用开发策划」选择，（2）409 乐观锁冲突弹窗。
 */
const props = defineProps<{
  ctx: PageContext
  scopeLabel: string
  /** 目标定义页传项目 id：页头要能选「引用哪个开发策划版本」 */
  projectId?: string | null
}>()
const toast = useToast()
const meta = useMetaStore()
const auth = useAuthStore()
const approvalStore = useApprovalStore()

const data = computed(() => props.ctx.data.value)
const rev = computed(() => data.value?.revision ?? null)
const isHistory = computed(() => props.ctx.isHistory.value)
const perm = computed(() => props.ctx.permissions.value)
const actorId = computed(() => perm.value?.user_id ?? auth.currentUserId)

function fail(e: unknown, fallback: string) {
  toast.push(e instanceof ApiError ? e.message : fallback, 'err')
}

async function onPickVersion(id: string | null) {
  try {
    await props.ctx.switchRevision(id)
  } catch (e) {
    fail(e, '切换版本失败')
  }
}

async function onSubmit(payload: { reason: string | null; comment: string | null }) {
  try {
    await props.ctx.submit(payload)
    toast.push('已提交审批，等待审批人处理')
  } catch (e) {
    fail(e, '提交审批失败')
  }
}

async function onCancelSubmit() {
  try {
    await props.ctx.cancelSubmit()
    toast.push('已撤销提交，版本退回草稿')
  } catch (e) {
    fail(e, '撤销提交失败')
  }
}

async function onApprove(payload: { approvalId: string; comment: string | null }) {
  try {
    const res = await approvalStore.approve(payload.approvalId, payload.comment)
    await props.ctx.refreshAfterAction()
    if (props.projectId) meta.invalidateProjectRevisions(props.projectId)
    const next = res.next_draft ? `，已自动开 V${res.next_draft.rev_no} 草稿` : ''
    toast.push(`已通过并发布 V${res.revision.rev_no}${next}`)
  } catch (e) {
    fail(e, '审批失败')
  }
}

async function onReject(payload: { approvalId: string; comment: string }) {
  try {
    await approvalStore.reject(payload.approvalId, payload.comment)
    await props.ctx.refreshAfterAction()
    toast.push('已驳回，版本退回草稿')
  } catch (e) {
    fail(e, '驳回失败')
  }
}

async function onPublish(reason: string | null) {
  try {
    await props.ctx.publish(reason ?? undefined)
    if (props.projectId) meta.invalidateProjectRevisions(props.projectId)
    toast.push('已发布，该版本冻结；已自动开下一版草稿')
  } catch (e) {
    fail(e, '发布失败')
  }
}

async function onRestore(fromRevisionId: string) {
  try {
    await props.ctx.restore(fromRevisionId)
    toast.push('已把历史版内容恢复到当前草稿')
  } catch (e) {
    fail(e, '恢复失败')
  }
}

/* ---------------------------------------------------------------- 冲突处理 */
const conflict = computed(() => props.ctx.conflict.value)
const busy = ref(false)
async function conflictRefresh() {
  busy.value = true
  try {
    await props.ctx.resolveConflictRefresh()
    toast.push('已刷新为服务器最新值，你的未保存改动已放弃')
  } catch (e) {
    fail(e, '刷新失败')
  } finally {
    busy.value = false
  }
}
async function conflictForce() {
  busy.value = true
  try {
    await props.ctx.resolveConflictForce()
    toast.push('已用你的值覆盖保存')
  } catch (e) {
    fail(e, '覆盖保存失败')
  } finally {
    busy.value = false
  }
}

/* ---------------------------------------------------------------- 引用开发策划 */
const refBusy = ref(false)
const refOptions = computed<Revision[]>(() => (props.projectId ? meta.projectRevisions[props.projectId] ?? [] : []))
const latestPublished = computed<Revision | null>(() => {
  const list = refOptions.value.filter((r) => r.status === 'published')
  return list.length ? list.reduce((a, b) => (b.rev_no > a.rev_no ? b : a)) : null
})

async function loadRefOptions() {
  if (!props.projectId) return
  try {
    await meta.loadProjectRevisions(props.projectId)
  } catch {
    /* 拿不到引用版本列表时不挡页面，下拉只显示「跟随最新」 */
  }
}

/** 引用状态提示：跟随最新但上游已更新（stale），或钉住的版本落后于最新已发布 */
const pinInfo = computed(() => data.value?.ref_pin ?? null)
const upstreamHint = computed<{ kind: 'stale' | 'newer'; latest: Revision } | null>(() => {
  const p = pinInfo.value
  const latest = latestPublished.value
  if (!p || !latest) return null
  if (!p.pinned && p.stale) return { kind: 'stale', latest }
  if (p.pinned && latest.rev_no > (p.rev_no ?? 0)) return { kind: 'newer', latest }
  return null
})

async function onPickRef(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  refBusy.value = true
  try {
    await props.ctx.pin(value === 'latest' ? null : value)
    if (props.projectId) await meta.loadProjectRevisions(props.projectId, true)
    toast.push(value === 'latest' ? '已改回跟随最新已发布' : '已钉住该引用版本')
  } catch (e) {
    fail(e, '设置引用失败')
  } finally {
    refBusy.value = false
  }
}

/** 一键改为引用上游最新已发布版（消除 stale / 落后提示，钉到该版） */
async function adoptLatest() {
  const hint = upstreamHint.value
  if (!hint || !props.projectId) return
  refBusy.value = true
  try {
    await props.ctx.pin(hint.latest.id)
    await meta.loadProjectRevisions(props.projectId, true)
    toast.push(`已改为引用开发策划 V${hint.latest.rev_no}`)
  } catch (e) {
    fail(e, '设置引用失败')
  } finally {
    refBusy.value = false
  }
}

onMounted(loadRefOptions)
</script>

<template>
  <div v-if="rev">
    <ApprovalBar
      :rev="rev"
      :revisions="props.ctx.revisions.value"
      :scope-label="scopeLabel"
      :can-edit="props.ctx.editable.value"
      :has-edit-perm="Boolean(perm?.can_edit)"
      :can-submit="Boolean(perm?.can_submit) && Boolean(perm?.can_edit)"
      :can-approve="Boolean(perm?.can_approve)"
      :is-admin="Boolean(perm?.is_admin)"
      :actor-id="actorId"
      :pending-approval="props.ctx.pendingApproval.value"
      :pending-count="props.ctx.pendingCount.value"
      :saving="props.ctx.saving.value"
      show-save
      @pick-version="onPickVersion"
      @flush="props.ctx.flush()"
      @submit="onSubmit"
      @cancel-submit="onCancelSubmit"
      @approve="onApprove"
      @reject="onReject"
      @publish="onPublish"
      @restore="onRestore"
    />

    <!-- 目标定义页：引用开发策划 -->
    <div v-if="projectId && data" class="card" style="padding: 10px 18px">
      <div class="hstack wrap" style="gap: 10px">
        <span class="small muted">引用开发策划</span>
        <select
          class="select"
          style="width: 240px; height: 28px"
          :disabled="refBusy || isHistory || !props.ctx.editable.value"
          :value="pinInfo?.pinned ? pinInfo.revision_id ?? 'latest' : 'latest'"
          @change="onPickRef"
        >
          <option value="latest">跟随最新已发布（活表）</option>
          <option v-for="v in refOptions.filter((r) => r.status === 'published')" :key="v.id" :value="v.id">
            V{{ v.rev_no }}{{ v.reason ? ' · ' + v.reason.slice(0, 12) : '' }}
          </option>
        </select>
        <span class="tag" :class="{ local: pinInfo?.pinned }">
          {{ pinInfo?.pinned ? `已钉住 V${pinInfo.rev_no ?? '—'}` : `当前 V${pinInfo?.rev_no ?? '—'}` }}
        </span>
        <template v-if="upstreamHint">
          <span
            class="badge warn"
            :title="
              upstreamHint.kind === 'stale'
                ? '开发策划已发布更新版本，本页「本项目输入」按最新版计算'
                : '开发策划有比当前钉住版本更新的已发布版本'
            "
          >
            {{ upstreamHint.kind === 'stale' ? '开发策划已更新' : '有新版本' }} V{{ upstreamHint.latest.rev_no }}
          </span>
          <button class="btn sm" :disabled="refBusy || isHistory || !props.ctx.editable.value" @click="adoptLatest">
            采用 V{{ upstreamHint.latest.rev_no }}
          </button>
        </template>
        <span class="small muted">提交审批/审批通过时引用会冻结为 pinned 版本</span>
      </div>
    </div>

    <div v-if="props.ctx.error.value && !conflict" class="small" style="color: var(--bad); margin: -6px 0 12px">
      {{ props.ctx.error.value }}
    </div>
  </div>

  <!-- 409 乐观锁冲突弹窗 -->
  <div v-if="conflict && conflict.length" class="mask">
    <div class="modal" style="max-width: 560px">
      <div class="modal-head">保存冲突：这些格子已被其他人修改（409 STALE_VERSION）</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          你提交的整批改动都没有落库。请选择「采用服务器最新值」放弃自己的未保存改动，或「用我的值覆盖」强制保存。
        </p>
        <table class="grid">
          <thead>
            <tr>
              <th>字段</th>
              <th>维度 / 表单</th>
              <th>你基于的版本</th>
              <th>服务器当前版本</th>
              <th>最后修改人</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(c, i) in conflict" :key="i">
              <td class="mono small">{{ c.field_key ?? c.form_key ?? '—' }}</td>
              <td class="mono small">{{ c.dim_key ?? c.section_key ?? '—' }}</td>
              <td class="small">V{{ c.expected_version ?? '—' }}</td>
              <td class="small">V{{ c.current_version ?? '—' }}</td>
              <td class="small muted">{{ fmtDateTime(c.updated_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="modal-foot">
        <button class="btn" :disabled="busy" @click="conflictRefresh">采用服务器最新值（放弃我的改动）</button>
        <button class="btn primary" :disabled="busy" @click="conflictForce">用我的值覆盖</button>
      </div>
    </div>
  </div>
</template>