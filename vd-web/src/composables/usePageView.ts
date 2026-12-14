import { computed, ref, shallowRef } from 'vue'
import type { ComputedRef, Ref, ShallowRef } from 'vue'
import { api, ApiError } from '@/api/client'
import type { Cell, CellIn, FormValueIn, PageRow, PageView, Revision, SourceIn } from '@/api/types'

/** 一格的身份：行 + 字段 + 维度。字符串在前后端都用同一个拼接规则。 */
export const cellKey = (rowId: string, fieldKey: string, dimKey: string) => `${rowId}|${fieldKey}|${dimKey}`

/** 页面挂在谁名下：sub = 子项目（目标定义），platform = 平台（平台开发 8 个页面） */
export type PageScope = { kind: 'sub' | 'platform'; id: () => string }

export interface PageContext {
  data: ShallowRef<PageView | null>
  loading: Ref<boolean>
  saving: Ref<boolean>
  error: Ref<string | null>
  pendingCount: ComputedRef<number>
  editable: ComputedRef<boolean>
  /** 当前正在看的是不是历史版（只读视图） */
  isHistory: ComputedRef<boolean>
  cellOf: (rowId: string, fieldKey: string, dimKey: string) => Cell | null
  isPending: (rowId: string, fieldKey: string, dimKey: string) => boolean
  setCell: (rowId: string, fieldKey: string, dimKey: string, cell: Cell | null) => void
  flush: () => Promise<void>
  load: (opts?: { revision?: string; refRevision?: string }) => Promise<void>
  /** 切到某一版查看；传 null 回到当前草稿 */
  switchRevision: (revisionId: string | null) => Promise<void>
  boot: () => Promise<void>
  revisions: Ref<Revision[]>
  loadRevisions: () => Promise<void>
  publish: (reason?: string) => Promise<void>
  openDraft: () => Promise<void>
  pin: (refRevisionId: string | null) => Promise<void>
  saveSources: (sources: SourceIn[]) => Promise<void>
  saveForm: (items: FormValueIn[]) => Promise<void>
  bdsFill: () => Promise<{ updated: number } | void>
  addNote: (note: { note_type: string; panel_key?: string; row_id?: string; content: string }) => Promise<void>
}

/**
 * 页面装配结果的前端侧状态。
 *
 * 三条规则：
 * 1. 值只有一份真相（后端 payload）；本地只存"还没提交出去的格子"（pending）。
 * 2. 编辑走防抖批量 PUT，一次请求提交整片改动，天然幂等。
 * 3. 保存成功后直接用后端回传的 payload 替换本地状态，不在前端重算判定。
 *
 * 平台页与车型页共用这套状态机，区别只在 URL 前缀与版本列表接口。
 */
export function usePageView(scope: PageScope, pageKey: string): PageContext {
  const data = shallowRef<PageView | null>(null)
  const revisions = ref<Revision[]>([])
  const loading = ref(false)
  const saving = ref(false)
  const error = ref<string | null>(null)
  const pending = ref<Record<string, CellIn>>({})
  let timer: number | undefined
  let inflight: Promise<void> | null = null

  const base = () => (scope.kind === 'platform' ? `/platforms/${scope.id()}` : `/sub-projects/${scope.id()}`)
  const revisionsPath = () => `${base()}/revisions`

  /** 本页停靠版本：只看不存，刷新后还停在那一版，按路径记忆 */
  const stopKey = () => `vd.stopRev:${window.location.pathname}`
  const readStop = (): string | null => {
    try {
      return window.localStorage.getItem(stopKey())
    } catch {
      return null
    }
  }
  const writeStop = (id: string | null) => {
    try {
      if (id) window.localStorage.setItem(stopKey(), id)
      else window.localStorage.removeItem(stopKey())
    } catch {
      /* 隐私模式忽略 */
    }
  }

  const rowIndex = computed(() => {
    const map = new Map<string, PageRow>()
    for (const panel of data.value?.panels ?? []) {
      for (const row of panel.rows) map.set(row.row_id, row)
    }
    return map
  })

  const pendingCount = computed(() => Object.keys(pending.value).length)
  const editable = computed(() => Boolean(data.value?.revision.is_editable))
  const isHistory = computed(() => Boolean(data.value && data.value.revision.status !== 'draft'))

  function cellOf(rowId: string, fieldKey: string, dimKey: string): Cell | null {
    const pendingCell = pending.value[cellKey(rowId, fieldKey, dimKey)]
    if (pendingCell) return pendingCell
    return rowIndex.value.get(rowId)?.values[`${fieldKey}|${dimKey}`] ?? null
  }

  function isPending(rowId: string, fieldKey: string, dimKey: string): boolean {
    return Boolean(pending.value[cellKey(rowId, fieldKey, dimKey)])
  }

  function setCell(rowId: string, fieldKey: string, dimKey: string, cell: Cell | null) {
    const key = cellKey(rowId, fieldKey, dimKey)
    if (!cell) {
      // 清空：显式写一个空 plain，保证后端也删掉旧值
      pending.value = { ...pending.value, [key]: { row_id: rowId, field_key: fieldKey, dim_key: dimKey, value_form: 'plain', num_min: null, num_max: null } }
    } else {
      pending.value = {
        ...pending.value,
        [key]: {
          row_id: rowId,
          field_key: fieldKey,
          dim_key: dimKey,
          value_form: cell.value_form,
          num_min: cell.num_min ?? null,
          num_max: cell.num_max ?? null,
          text_value: cell.text_value ?? null,
        },
      }
    }
    schedule()
  }

  function schedule() {
    window.clearTimeout(timer)
    timer = window.setTimeout(() => void flush(), 450)
  }

  async function flush(): Promise<void> {
    if (inflight) return inflight
    if (!pendingCount.value) return
    const snapshot = { ...pending.value }
    saving.value = true
    inflight = (async () => {
      try {
        const resp = await api.put<PageView>(`${base()}/pages/${pageKey}/cells`, {
          items: Object.values(snapshot),
        })
        data.value = resp
        const next = { ...pending.value }
        for (const key of Object.keys(snapshot)) {
          // 提交期间用户又改了同一格：保留新的 pending，不要被覆盖
          if (next[key] === snapshot[key]) delete next[key]
        }
        pending.value = next
        error.value = null
      } catch (e) {
        error.value = e instanceof ApiError ? e.message : '保存失败'
      } finally {
        saving.value = false
        inflight = null
      }
    })()
    return inflight
  }

  async function load(opts: { revision?: string; refRevision?: string } = {}) {
    loading.value = true
    try {
      const params = new URLSearchParams()
      if (opts.revision) params.set('revision', opts.revision)
      if (opts.refRevision) params.set('ref_revision', opts.refRevision)
      const qs = params.toString()
      data.value = await api.get<PageView>(`${base()}/pages/${pageKey}${qs ? `?${qs}` : ''}`)
      pending.value = {}
      error.value = null
    } catch (e) {
      // 停靠的历史版失效（被回滚/删库）时回退到当前版，不留白屏
      if (opts.revision && opts.revision !== 'current') {
        writeStop(null)
        return load()
      }
      error.value = e instanceof ApiError ? e.message : '加载失败'
    } finally {
      loading.value = false
    }
  }

  /** 切版本查看：历史版只读，纯内存视图，不动活表 */
  async function switchRevision(revisionId: string | null) {
    if (pendingCount.value) await flush()
    writeStop(revisionId)
    await load({ revision: revisionId ?? 'current' })
  }

  /** 首次进入：恢复上次停靠的版本（失效自动回退） */
  async function boot() {
    await loadRevisions()
    const stop = readStop()
    if (stop) await load({ revision: stop })
    else await load()
  }

  async function loadRevisions() {
    try {
      revisions.value = await api.get<Revision[]>(revisionsPath())
    } catch {
      revisions.value = []
    }
  }

  /** 升版 = 归档当前草稿 + 立刻克隆出下一版草稿，用户升完就能接着改 */
  async function publish(reason?: string) {
    const rev = data.value?.revision
    if (!rev) return
    await flush()
    await api.post(`/revisions/${rev.id}/publish`, { reason: reason ?? null })
    await api.post(`/revisions/${rev.id}/draft`)
    writeStop(null)
    await load()
    await loadRevisions()
  }

  async function openDraft() {
    const rev = data.value?.revision
    if (!rev) return
    await api.post(`/revisions/${rev.id}/draft`)
    writeStop(null)
    await load()
    await loadRevisions()
  }

  /** 引用开发策划：传版本 id 钉住，传 null 跟随最新已发布 */
  async function pin(refRevisionId: string | null) {
    await api.put(`${base()}/pages/${pageKey}/pin`, { ref_revision_id: refRevisionId })
    const viewing = data.value?.revision.id
    await load(viewing ? { revision: viewing } : {})
  }

  async function saveSources(sources: SourceIn[]) {
    await flush()
    data.value = await api.put<PageView>(`${base()}/pages/${pageKey}/sources`, sources)
  }

  /** 表单值：一次提交本页改过的格子，后端按 (页, 分组, 字段) upsert */
  async function saveForm(items: FormValueIn[]) {
    if (!items.length) return
    saving.value = true
    try {
      data.value = await api.put<PageView>(`${base()}/pages/${pageKey}/form`, { items })
      error.value = null
    } catch (e) {
      error.value = e instanceof ApiError ? e.message : '保存失败'
      throw e
    } finally {
      saving.value = false
    }
  }

  async function bdsFill() {
    const res = await api.post<{ updated: number }>(`${base()}/pages/${pageKey}/bds-fill`)
    await load()
    return res
  }

  async function addNote(note: { note_type: string; panel_key?: string; row_id?: string; content: string }) {
    await api.post(`${base()}/pages/${pageKey}/notes`, { page_key: pageKey, ...note })
    await load()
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
    setCell,
    flush,
    load,
    switchRevision,
    boot,
    revisions,
    loadRevisions,
    publish,
    openDraft,
    pin,
    saveSources,
    saveForm,
    bdsFill,
    addNote,
  }
}