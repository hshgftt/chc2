import { computed } from 'vue'
import type { ComputedRef } from 'vue'
import type { Cell, FormValueIn, PageRow, PageView, Revision, SourceIn } from '@/api/types'
import { cellKey, slotKeyOf, usePageViewStore } from '@/stores/pageView'
import type { PageScopeKind } from '@/stores/pageView'

export { cellKey }

/** 页面挂在谁名下：sub = 子项目（目标定义），platform = 平台（平台开发 8 个页面） */
export type PageScope = { kind: PageScopeKind; id: () => string }

export interface PageContext {
  data: ComputedRef<PageView | null>
  loading: ComputedRef<boolean>
  saving: ComputedRef<boolean>
  error: ComputedRef<string | null>
  pendingCount: ComputedRef<number>
  editable: ComputedRef<boolean>
  /** 当前正在看的是不是历史版（只读视图） */
  isHistory: ComputedRef<boolean>
  cellOf: (rowId: string, fieldKey: string, dimKey: string) => Cell | null
  isPending: (rowId: string, fieldKey: string, dimKey: string) => boolean
  setCell: (rowId: string, fieldKey: string, dimKey: string, cell: Cell | null) => void
  flush: () => Promise<void>
  load: (opts?: { revision?: string }) => Promise<void>
  /** 切到某一版查看；传 null 回到当前草稿 */
  switchRevision: (revisionId: string | null) => Promise<void>
  boot: () => Promise<void>
  revisions: ComputedRef<Revision[]>
  loadRevisions: () => Promise<void>
  publish: (reason?: string) => Promise<void>
  openDraft: () => Promise<void>
  pin: (refRevisionId: string | null) => Promise<void>
  saveSources: (sources: SourceIn[]) => Promise<void>
  saveForm: (items: FormValueIn[]) => Promise<void>
  bdsFill: () => Promise<{ updated: number }>
  addNote: (note: { note_type: string; panel_key?: string; row_id?: string; content: string }) => Promise<void>
}

/**
 * 页面装配结果的「组件门面」：状态与动作都在 Pinia 的 pageView store 里（按页面分槽，
 * 切页不丢、可进 devtools），这里只把当前页的槽位包成组件习惯的 PageContext。
 *
 * 三条规则（状态机本身在 store 里）：
 * 1. 值只有一份真相（后端 payload）；本地只存"还没提交出去的格子"（pending）。
 * 2. 编辑走防抖批量 PUT，一次请求提交整片改动，天然幂等。
 * 3. 保存成功后直接用后端回传的 payload 替换本地状态，不在前端重算判定。
 */
export function usePageView(scope: PageScope, pageKey: string): PageContext {
  const store = usePageViewStore()
  const key = slotKeyOf(scope.kind, scope.id(), pageKey)
  store.ensureSlot(key, window.location.pathname)
  const slot = computed(() => store.slots[key])

  const data = computed(() => slot.value.data)
  const revisions = computed(() => slot.value.revisions)
  const loading = computed(() => slot.value.loading)
  const saving = computed(() => slot.value.saving)
  const error = computed(() => slot.value.error)
  const pendingCount = computed(() => Object.keys(slot.value.pending).length)
  const editable = computed(() => Boolean(slot.value.data?.revision.is_editable))
  const isHistory = computed(() => Boolean(slot.value.data && slot.value.data.revision.status !== 'draft'))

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

  return {
    data,
    loading,
    saving,
    error,
    pendingCount,
    editable,
    isHistory,
    cellOf,
    isPending,
    setCell: (rowId, fieldKey, dimKey, cell) => store.setCell(key, rowId, fieldKey, dimKey, cell),
    flush: () => store.flush(key),
    load: (opts) => store.loadSlot(key, opts),
    switchRevision: (revisionId) => store.switchRevision(key, revisionId),
    boot: () => store.boot(key),
    revisions,
    loadRevisions: () => store.loadRevisions(key),
    publish: (reason) => store.publish(key, reason),
    openDraft: () => store.openDraft(key),
    pin: (refRevisionId) => store.pin(key, refRevisionId),
    saveSources: (sources) => store.saveSources(key, sources),
    saveForm: (items) => store.saveForm(key, items),
    bdsFill: () => store.bdsFill(key),
    addNote: (note) => store.addNote(key, note),
  }
}