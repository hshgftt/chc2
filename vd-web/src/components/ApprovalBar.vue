<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Approval, Revision } from '@/api/types'
import { useToast } from '@/composables/useToast'
import { fmtDate, fmtDateTime } from '@/utils/time'

/**
 * 版本 / 审批条（展示组件，不直接调接口）：
 * 页面（目标定义 / 平台各页）和开发策划页共用，区别只在宿主传进来的动作。
 *
 * 状态机（后端 versioning.py）：
 *   draft --提交审批--> pending_review --通过--> published（并自动克隆下一版草稿）
 *                          |--驳回--> draft
 *                          |--撤销--> draft
 *   published 只读快照；可「恢复此版本到草稿」把它的值写回当前草稿。
 */
const props = defineProps<{
  rev: Revision
  revisions: Revision[]
  scopeLabel: string
  /** 当前用户在该作用域有没有编辑权限（没有则整页只读） */
  canEdit: boolean
  /** 当前用户在本作用域有没有编辑权限（只看权限本身，不看版本状态；用于「只读权限」徽标） */
  hasEditPerm?: boolean
  /** 能否提交审批（编辑权限 + 版本是草稿） */
  canSubmit: boolean
  /** 能否审批 */
  canApprove: boolean
  /** 管理员可「直接发布」与撤销他人提交 */
  isAdmin: boolean
  /** 当前用户 id（判断审批单是否本人提交） */
  actorId: string
  /** 本作用域最新的待审批单（审批中时由宿主传入） */
  pendingApproval?: Approval | null
  /** 页面有格子待保存时传（开发策划页即时保存，不传） */
  pendingCount?: number
  saving?: boolean
  showSave?: boolean
}>()

const emit = defineEmits<{
  (e: 'pick-version', versionId: string | null): void
  (e: 'flush'): void
  (e: 'submit', payload: { reason: string | null; comment: string | null }): void
  (e: 'cancel-submit'): void
  (e: 'approve', payload: { approvalId: string; comment: string | null }): void
  (e: 'reject', payload: { approvalId: string; comment: string }): void
  (e: 'publish', reason: string | null): void
  (e: 'restore', fromRevisionId: string): void
}>()

const toast = useToast()

const draft = computed<Revision | null>(() => props.revisions.find((r) => r.status === 'draft') ?? null)
const pendingRev = computed<Revision | null>(
  () => props.revisions.find((r) => r.status === 'pending_review') ?? null,
)
const viewingPublished = computed(() => props.rev.status === 'published')
const viewingPending = computed(() => props.rev.status === 'pending_review')
const viewingDraft = computed(() => props.rev.status === 'draft')

const currentLabel = computed(() => {
  if (draft.value) return `最新（V${draft.value.rev_no} 草稿）`
  if (pendingRev.value) return `最新（V${pendingRev.value.rev_no} 审批中）`
  return '最新（已发布）'
})

const statusText = computed(() => {
  if (props.rev.status === 'draft') return '草稿'
  if (props.rev.status === 'pending_review') return '审批中 · 锁写'
  return '历史版 · 只读'
})
const statusClass = computed(() => {
  if (props.rev.status === 'draft') return 'warn'
  if (props.rev.status === 'pending_review') return 'warn'
  return 'ok'
})
const versionLabel = (v: Revision) => {
  const s = v.status === 'draft' ? '草稿' : v.status === 'pending_review' ? '审批中' : '已发布'
  return `V${v.rev_no} · ${s}${v.published_at ? ` · ${fmtDate(v.published_at).slice(5, 10)}` : ''}`
}

const needReason = computed(() => props.rev.rev_no > 1)
const canDecide = computed(() => Boolean(props.pendingApproval?.can_decide) && props.canApprove)
const canCancel = computed(() => {
  if (!viewingPending.value || !props.pendingApproval) return false
  return props.isAdmin || props.actorId === props.pendingApproval.submitted_by
})
/** 已发布历史版能否恢复到草稿：必须有一个可写的草稿（不处于审批中）且有编辑权限。
 *  注意：看历史版时版本本身不可编辑（canEdit=false），所以这里看权限（hasEditPerm），不看 canEdit。 */
const canRestore = computed(
  () => viewingPublished.value && Boolean(props.hasEditPerm ?? props.canEdit) && Boolean(draft.value),
)

type ModalKind = 'submit' | 'publish' | 'approve' | 'reject' | 'restore'
const modal = ref<ModalKind | null>(null)
const reason = ref('')
const comment = ref('')

function open(kind: ModalKind) {
  reason.value = ''
  comment.value = ''
  modal.value = kind
}
function close() {
  modal.value = null
}

function onPickVersion(e: Event) {
  const value = (e.target as HTMLSelectElement).value
  emit('pick-version', value === 'current' ? null : value)
}

function doSubmit() {
  if (props.rev.rev_no > 1 && !reason.value.trim()) {
    toast.push('第 2 版起提交必须填写升版原因', 'err')
    return
  }
  emit('submit', { reason: reason.value.trim() || null, comment: comment.value.trim() || null })
  close()
}

function doPublish() {
  if (props.rev.rev_no > 1 && !reason.value.trim()) {
    toast.push('第 2 版起发布必须填写升版原因', 'err')
    return
  }
  emit('publish', reason.value.trim() || null)
  close()
}

function doApprove() {
  if (!props.pendingApproval) return
  emit('approve', { approvalId: props.pendingApproval.id, comment: comment.value.trim() || null })
  close()
}

function doReject() {
  if (!props.pendingApproval) return
  if (!comment.value.trim()) {
    toast.push('驳回必须填写意见', 'err')
    return
  }
  emit('reject', { approvalId: props.pendingApproval.id, comment: comment.value.trim() })
  close()
}

function doRestore() {
  const fromId = props.rev.id
  emit('restore', fromId)
  close()
}
</script>

<template>
  <div class="card approval-bar">
    <div class="hstack wrap" style="gap: 10px">
      <span class="badge">{{ scopeLabel }}</span>

      <select class="select" style="width: 200px; height: 28px" :value="viewingPublished ? rev.id : 'current'" @change="onPickVersion">
        <option value="current">{{ currentLabel }}</option>
        <option v-for="v in revisions" :key="v.id" :value="v.id">{{ versionLabel(v) }}</option>
      </select>

      <span class="badge" :class="statusClass">{{ statusText }}</span>
      <span v-if="rev.published_at" class="small muted">发布于 {{ fmtDate(rev.published_at) }}</span>
      <span
        v-if="hasEditPerm === false && !viewingPublished"
        class="badge gray"
        title="当前账号在该作用域没有编辑权限"
      >
        只读权限
      </span>

      <button v-if="viewingPublished" class="btn sm" @click="emit('pick-version', null)">回到当前版</button>
      <button
        v-if="viewingPublished"
        class="btn sm"
        :disabled="!canRestore"
        :title="canRestore ? '把这个历史版的值与引用写回当前草稿（覆盖草稿现有内容）' : '没有可写的草稿或没有编辑权限'"
        @click="open('restore')"
      >
        恢复此版本到草稿
      </button>

      <div class="spacer" style="flex: 1" />

      <template v-if="showSave && !viewingPublished">
        <span v-if="pendingCount" class="badge gray">待保存 {{ pendingCount }} 格</span>
        <span v-if="saving" class="badge gray">保存中…</span>
        <button class="btn sm" :disabled="!canEdit || !pendingCount" @click="emit('flush')">立即保存</button>
      </template>

      <template v-if="viewingDraft">
        <button
          v-if="canEdit"
          class="btn sm primary"
          :disabled="!canSubmit"
          :title="canSubmit ? '' : '没有提交审批的权限'"
          @click="open('submit')"
        >
          提交审批
        </button>
        <button v-if="isAdmin" class="btn sm" title="管理员可直接发布，无需审批" @click="open('publish')">直接发布</button>
      </template>

      <template v-if="viewingPending">
        <button v-if="canDecide" class="btn sm primary" @click="open('approve')">通过</button>
        <button v-if="canDecide" class="btn sm danger" @click="open('reject')">驳回</button>
        <button v-if="canCancel" class="btn sm" @click="emit('cancel-submit')">撤销提交</button>
      </template>
    </div>

    <!-- 已发布：只读提示 -->
    <div v-if="viewingPublished" class="history-note">
      <strong>V{{ rev.rev_no }} 已归档，只读。</strong>
      历史版为发布时的快照，不支持保存；如需修改请回到当前版编辑后重新提交审批。
      <span v-if="canRestore">也可以点「恢复此版本到草稿」，把它的内容写回当前草稿（草稿现有内容会被覆盖）。</span>
      <div v-if="rev.reason" class="small muted" style="margin-top: 4px">本版升版原因：{{ rev.reason }}</div>
    </div>

    <!-- 审批中：谁提交的、何时、原因 -->
    <div v-if="viewingPending" class="history-note">
      <strong>V{{ rev.rev_no }} 已提交审批，审批通过或撤销前整页锁定不可编辑。</strong>
      <template v-if="pendingApproval">
        提交人 {{ pendingApproval.submitted_by_name ?? '—' }}，提交时间 {{ fmtDateTime(pendingApproval.submitted_at) }}。
        <template v-if="pendingApproval.reason">升版原因：{{ pendingApproval.reason }}。</template>
        <template v-if="pendingApproval.comment">说明：{{ pendingApproval.comment }}。</template>
      </template>
      <template v-else-if="rev.reason">升版原因：{{ rev.reason }}。</template>
      <div v-if="!canDecide && !canCancel" class="small muted" style="margin-top: 4px">
        等待审批人（或管理员）处理；提交人本人不能审批自己的提交。
      </div>
    </div>
  </div>

  <!-- 提交审批 -->
  <div v-if="modal === 'submit'" class="mask" @click.self="close">
    <div class="modal" style="max-width: 480px">
      <div class="modal-head">提交审批：V{{ rev.rev_no }} 草稿</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          提交后本版本进入「审批中」并锁定不可编辑；审批人通过后发布为归档版本，并自动克隆出下一版草稿。驳回或撤销后退回草稿。
          目标定义的引用会在提交/通过时冻结为当前项目最新已发布版。
        </p>
        <div class="field" style="margin-bottom: 10px">
          <label>升版原因{{ needReason ? '（必填）' : '（首发可留空）' }}</label>
          <textarea v-model="reason" class="textarea" placeholder="例：基础车由汉改为海豹，客观目标按新平台重算" />
        </div>
        <div class="field">
          <label>提交说明（可选）</label>
          <textarea v-model="comment" class="textarea" style="min-height: 48px" placeholder="给审批人的补充说明" />
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="close">取消</button>
        <button class="btn primary" @click="doSubmit">提交审批</button>
      </div>
    </div>
  </div>

  <!-- 管理员直接发布 -->
  <div v-if="modal === 'publish'" class="mask" @click.self="close">
    <div class="modal" style="max-width: 460px">
      <div class="modal-head">直接发布：把 V{{ rev.rev_no }} 发布为归档版本（管理员）</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          跳过审批直接发布；发布后该版本冻结、不可修改，并自动克隆出下一版草稿。普通用户请使用「提交审批」。
        </p>
        <div class="field">
          <label>升版原因{{ needReason ? '（必填）' : '（首发可留空）' }}</label>
          <textarea v-model="reason" class="textarea" />
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="close">取消</button>
        <button class="btn primary" @click="doPublish">确认发布</button>
      </div>
    </div>
  </div>

  <!-- 审批通过 -->
  <div v-if="modal === 'approve'" class="mask" @click.self="close">
    <div class="modal" style="max-width: 460px">
      <div class="modal-head">审批通过：{{ scopeLabel }} V{{ rev.rev_no }}</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">通过后该版本立即发布、内容冻结，并自动克隆出下一版草稿。</p>
        <div class="field">
          <label>审批意见（可选）</label>
          <textarea v-model="comment" class="textarea" style="min-height: 48px" />
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="close">取消</button>
        <button class="btn primary" @click="doApprove">确认通过</button>
      </div>
    </div>
  </div>

  <!-- 驳回 -->
  <div v-if="modal === 'reject'" class="mask" @click.self="close">
    <div class="modal" style="max-width: 460px">
      <div class="modal-head">驳回：{{ scopeLabel }} V{{ rev.rev_no }}</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">驳回后版本退回草稿，提交人可以继续修改后重新提交。</p>
        <div class="field">
          <label>驳回意见（必填）</label>
          <textarea v-model="comment" class="textarea" placeholder="说明需要补充或修改的内容" />
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="close">取消</button>
        <button class="btn primary" @click="doReject">确认驳回</button>
      </div>
    </div>
  </div>

  <!-- 恢复历史版到草稿 -->
  <div v-if="modal === 'restore'" class="mask" @click.self="close">
    <div class="modal" style="max-width: 480px">
      <div class="modal-head">恢复 V{{ rev.rev_no }} 到当前草稿</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          会把 V{{ rev.rev_no }} 的全部值、引用与备注写回当前草稿<template v-if="draft">（V{{ draft.rev_no }}）</template>，
          <strong>覆盖草稿现有内容</strong>；历史版本身不会被修改。恢复后草稿可继续编辑或提交审批。
        </p>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="close">取消</button>
        <button class="btn primary" @click="doRestore">确认恢复</button>
      </div>
    </div>
  </div>
</template>