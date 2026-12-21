import { computed, watch } from 'vue'
import type { ComputedRef } from 'vue'
import type {
  Approval,
  Cell,
  ConflictItem,
  FormValueIn,
  PageRow,
  PageView,
  Permissions,
  Revision,
  SourceIn,
} from '@/api/types'
import { cellKey, slotKeyOf, scopeTypeOf, usePageViewStore } from '@/stores/pageView'
import type { PageScopeKind } from '@/stores/pageView'
import { useAuthStore } from '@/stores/auth'
import { useApprovalStore } from '@/stores/approval'

export { cellKey }

/** 页面挂在谁名下：sub = 子项目（目标定义），platform = 平台（平台开发 8 个页面） */
export type PageScope = { kind: PageScopeKind; id: () => string }

export interface PageContext {
  data: ComputedRef<PageView | null>
  loading: ComputedRef<boolean>
  saving: ComputedRef<boolean>
  error: ComputedRef<string | null>
  pendingCount: ComputedRef<number>
  /** 当前用户能否编辑本页：版本必须是草稿 + 有该作用域的编辑权限 */
  editable: ComputedRef<boolean>
  /** 当前正在看的是不是已发布的历史版（只读视图） */
  isHistory: ComputedRef<boolean>
  /** 当前查看的版本是不是审批中（锁写） */
  isPendingReview: ComputedRef<boolean>
  /** 当前用户在本作用域的权限（未加载 / 无权限为 null） */
  permissions: ComputedRef<Permissions | null>
  /** 本作用域当前待处理的审批单（无则 null） */
  pendingApproval: ComputedRef<Approval | null>
  /** 乐观锁冲突明细（保存返回 409 STALE_VERSION 时非空） */
  conflict: ComputedRef<ConflictItem[] | null>
  cellOf: (rowId: string, fieldKey: string, dimKey: string) => Cell | null
  isPending: (rowId: string, fieldKey: string, dimKey: string) => boolean
  setCell: (rowId: string, fieldKey: string, dimKey: string, cell: Cell | null) => void
  flush: (opts?: { force?: boolean }) => Promise<void>
  load: (opts?: { revision?: string }) => Promise<void>
  /** 切到某一版查看；传 null 回到当前工作版 */
  switchRevision: (revisionId: string | null) => Promise<void>
  boot: () => Promise<void>
  /** 重新拉当前版 + 版本列表 + 权限（提交/撤销/通过/驳回/恢复后） */
  refreshAfterAction: () => Promise<void>
  revisions: ComputedRef<Revision[]>
  loadRevisions: () => Promise<void>
  /** 提交审批（草稿 → pending_review）；第 2 版起 reason 必填（服务端校验） */
  submit: (payload?: { reason?: string | null; comment?: string | null }) => Promise<void>
  /** 撤销提交（提交人本人或管理员） */
  cancelSubmit: () => Promise<void>
  /** 管理员直接发布（普通用户请走提交审批） */
  publish: (reason?: string) => Promise<void>
  /** 把某个已发布历史版恢复写回当前草稿 */
  restore: (fromRevisionId: string) => Promise<void>
  openDraft: () => Promise<void>
  /** 冲突处理：放弃本地改动拉服务器最新 */
  resolveConflictRefresh: () => Promise<void>
  /** 冲突处理：用本地值强制覆盖 */
  resolveConflictForce: () => Promise<void>
  pin: (refRevisionId: string | null) => Promise<void>
  saveSources: (sources: SourceIn[]) => Promise<void>
  saveForm: (items: FormValueIn[]) => Promise<void>
  bdsFill: () => Promise<{ updated: number }>
  addNote: (note: { note_type: string; panel_key?: string; row_id?: string; content: string }) => Promise<void>
}

/**
 * 页面装配结果的「组件门面」：状态与动作都在 Pinia 的 pageView / auth / approval store 里，
 * 这里只把当前页的槽位包成组件习惯的 PageContext。
 *
 * 三条规则（状态机本身在 store 里）：
 * 1. 值只有一份真相（后端 payload）；本地只存"还没提交出去的格子"（pending）。
 * 2. 编辑走防抖批量 PUT（带乐观锁 version），一次请求提交整片改动，天然幂等。
 * 3. 保存成功后直接用后端回传的 payload 替换本地状态，不在前端重算判定。
 */
export function usePageView(scope: PageScope, pageKey: string): PageContext {
  const store = usePageViewStore()
  const auth = useAuthStore()
  const approvalStore = useApprovalStore()
  const key = slotKeyOf(scope.kind, scope.id(), pageKey)
  const scopeType = scopeTypeOf(scope.kind)
  store.ensureSlot(key, window.location.pathname)
  const slot = computed(() => store.slots[key])

  const data = computed(() => slot.value.data)
  const revisions = computed(() => slot.value.revisions)
  const loading = computed(() => slot.value.loading)
  const saving = computed(() => slot.value.saving)
  const error = computed(() => slot.value.error)
  const pendingCount = computed(() => Object.keys(slot.value.pending).length)
  const conflict = computed(() => slot.value.conflict)
  const permissions = computed(() => auth.permOf(scopeType, scope.id()))
  const editable = computed(
    () => Boolean(slot.value.data?.revision.is_editable) && Boolean(permissions.value?.can_edit),
  )
  const isHistory = computed(() => slot.value.data?.revision.status === 'published')
  const isPendingReview = computed(() => slot.value.data?.revision.status === 'pending_review')

  const pendingApproval = computed<Approval | null>(() => {
    const rev = slot.value.data?.revision
    if (!rev) return null
    return approvalStore.pendingByScope[`${rev.scope_type}:${rev.scope_id}`] ?? null
  })

  const rowIndex = computed(() => {
    const map = new Map<string, PageRow>()
    for (const panel of slot.value.data?.panels ?? []) {
      for (const row of panel.rows) map.set(row.row_id, row)
    }
    return map
  })

  function cellOf(rowId: string, fieldKey: string, dimKey: string): Cell | null {
    const pendingCell = slot.value.pending[cellKey(rowId, fieldKey, dimKey)]
    if (pendingCell) return pendingCell
    return rowIndex.value.get(rowId)?.values[`${fieldKey}|${dimKey}`] ?? null
  }

  function isPending(rowId: string, fieldKey: string, dimKey: string): boolean {
    return Boolean(slot.value.pending[cellKey(rowId, fieldKey, dimKey)])
  }

  async function loadPermissions(force = false): Promise<void> {
    await auth.loadPermissions(scopeType, scope.id(), force)
  }

  async function boot(): Promise<void> {
    await store.boot(key)
    await loadPermissions()
    const rev = slot.value.data?.revision
    if (rev) await approvalStore.loadPending(rev.scope_type, rev.scope_id, true)
  }

  async function refreshAfterAction(): Promise<void> {
    await store.reloadCurrent(key)
    await loadPermissions(true)
    const rev = slot.value.data?.revision
    if (rev) await approvalStore.loadPending(rev.scope_type, rev.scope_id, true)
    await approvalStore.loadTodo()
  }

  // 切用户：权限、待审批、当前页面状态都可能变，重新拉一遍
  watch(
    () => auth.userId,
    async () => {
      await loadPermissions(true)
      const rev = slot.value.data?.revision
      if (rev) await approvalStore.loadPending(rev.scope_type, rev.scope_id, true)
      await store.loadSlot(key, { revision: slot.value.data?.revision.status === 'draft' ? 'current' : slot.value.data?.revision.id })
    },
  )

  return {
    data,
    loading,
    saving,
    error,
    pendingCount,
    editable,
    isHistory,
    isPendingReview,
    permissions,
    pendingApproval,
    conflict,
    cellOf,
    isPending,
    setCell: (rowId, fieldKey, dimKey, cell) => store.setCell(key, rowId, fieldKey, dimKey, cell),
    flush: (opts) => store.flush(key, opts),
    load: (opts) => store.loadSlot(key, opts),
    switchRevision: (revisionId) => store.switchRevision(key, revisionId),
    boot,
    refreshAfterAction,
    revisions,
    loadRevisions: () => store.loadRevisions(key),
    submit: async (payload) => {
      await store.submit(key, payload)
      await loadPermissions(true)
      const rev = slot.value.data?.revision
      if (rev) await approvalStore.loadPending(rev.scope_type, rev.scope_id, true)
      await approvalStore.loadTodo()
    },
    cancelSubmit: async () => {
      await store.cancelSubmit(key)
      await refreshAfterAction()
    },
    publish: async (reason) => {
      await store.publish(key, reason)
      await refreshAfterAction()
    },
    restore: async (fromRevisionId) => {
      await store.restore(key, fromRevisionId)
      await refreshAfterAction()
    },
    openDraft: async () => {
      await store.openDraft(key)
      await refreshAfterAction()
    },
    resolveConflictRefresh: () => store.resolveConflictRefresh(key),
    resolveConflictForce: () => store.resolveConflictForce(key),
    pin: (refRevisionId) => store.pin(key, refRevisionId),
    saveSources: (sources) => store.saveSources(key, sources),
    saveForm: (items) => store.saveForm(key, items),
    bdsFill: () => store.bdsFill(key),
    addNote: (note) => store.addNote(key, note),
  }
}