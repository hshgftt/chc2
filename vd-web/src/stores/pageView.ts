import { defineStore } from 'pinia'
import { api, ApiError } from '@/api/client'
import type { Cell, CellIn, ConflictItem, FormValueIn, PageView, Revision, SourceIn } from '@/api/types'

/** 一格的身份：行 + 字段 + 维度。字符串在前后端都用同一个拼接规则。 */
export const cellKey = (rowId: string, fieldKey: string, dimKey: string) => `${rowId}|${fieldKey}|${dimKey}`

/** 页面挂在谁名下：sub = 子项目（目标定义），platform = 平台（平台开发 8 个页面） */
export type PageScopeKind = 'sub' | 'platform'

export const slotKeyOf = (kind: PageScopeKind, scopeId: string, pageKey: string) => `${kind}:${scopeId}:${pageKey}`

function parseSlotKey(key: string): { kind: PageScopeKind; scopeId: string; pageKey: string } {
  const [kind, scopeId, ...rest] = key.split(':')
  return { kind: kind as PageScopeKind, scopeId, pageKey: rest.join(':') }
}

const basePath = (kind: PageScopeKind, scopeId: string) =>
  kind === 'platform' ? `/platforms/${scopeId}` : `/sub-projects/${scopeId}`

/** 页面作用域 → 权限作用域（sub 页面挂在子项目下，权限沿 sub_project → project → platform 链继承） */
export const scopeTypeOf = (kind: PageScopeKind): 'sub_project' | 'platform' => (kind === 'platform' ? 'platform' : 'sub_project')

/** 一个「页面实例」的全部状态：同一页面反复进出不丢数据，切页回来秒开 */
export interface PageSlot {
  key: string
  kind: PageScopeKind
  scopeId: string
  pageKey: string
  /** 停靠版本（上次看的历史版）在 localStorage 里的键，按页面路径记忆 */
  stopKey: string
  data: PageView | null
  revisions: Revision[]
  loading: boolean
  saving: boolean
  error: string | null
  /** 尚未提交的格子改动（防抖批量 PUT） */
  pending: Record<string, CellIn>
  /** 乐观锁冲突明细：保存返回 409 STALE_VERSION 时写入，用户选择「刷新」或「覆盖」后清空 */
  conflict: ConflictItem[] | null
}

/** 防抖定时器与在途请求不放进响应式状态 */
const timers = new Map<string, number>()
const inflightFlush = new Map<string, Promise<void>>()

/**
 * 页面装配结果的前端侧状态（Pinia）。
 *
 * 规则：
 * 1. 值只有一份真相（后端 payload）；本地只存"还没提交出去的格子"（pending）。
 * 2. 编辑走防抖批量 PUT，一次请求提交整片改动；每格带服务端 version 走乐观锁，
 *    服务端发现被他人改过返回 409 STALE_VERSION + conflicts，整批不落库。
 * 3. 保存成功后直接用后端回传的 payload 替换本地状态，不在前端重算判定。
 * 4. 审批中（pending_review）与已发布版本只读；升版走「提交审批 → 审批通过发布」，管理员可直接发布。
 */
export const usePageViewStore = defineStore('pageView', {
  state: () => ({
    slots: {} as Record<string, PageSlot>,
  }),
  actions: {
    ensureSlot(key: string, pathname: string): PageSlot {
      if (!this.slots[key]) {
        const { kind, scopeId, pageKey } = parseSlotKey(key)
        this.slots[key] = {
          key,
          kind,
          scopeId,
          pageKey,
          stopKey: `vd.stopRev:${pathname}`,
          data: null,
          revisions: [],
          loading: false,
          saving: false,
          error: null,
          pending: {},
          conflict: null,
        }
      }
      return this.slots[key]
    },

    readStop(key: string): string | null {
      try {
        return window.localStorage.getItem(this.slots[key].stopKey)
      } catch {
        return null
      }
    },

    writeStop(key: string, id: string | null) {
      try {
        if (id) window.localStorage.setItem(this.slots[key].stopKey, id)
        else window.localStorage.removeItem(this.slots[key].stopKey)
      } catch {
        /* 隐私模式忽略 */
      }
    },

    /** 找某格当前服务端值（用于取 version；pending 里没有时就是它） */
    serverCell(key: string, rowId: string, fieldKey: string, dimKey: string): Cell | null {
      const slot = this.slots[key]
      for (const panel of slot.data?.panels ?? []) {
        for (const row of panel.rows) {
          if (row.row_id === rowId) return row.values[`${fieldKey}|${dimKey}`] ?? null
        }
      }
      return null
    },

    setCell(key: string, rowId: string, fieldKey: string, dimKey: string, cell: Cell | null) {
      const slot = this.slots[key]
      const server = this.serverCell(key, rowId, fieldKey, dimKey)
      const version = server?.version ?? null
      const k = cellKey(rowId, fieldKey, dimKey)
      const item: CellIn = cell
        ? {
            row_id: rowId,
            field_key: fieldKey,
            dim_key: dimKey,
            value_form: cell.value_form,
            num_min: cell.num_min ?? null,
            num_max: cell.num_max ?? null,
            text_value: cell.text_value ?? null,
            version,
          }
        : {
            row_id: rowId,
            field_key: fieldKey,
            dim_key: dimKey,
            value_form: 'plain',
            num_min: null,
            num_max: null,
            text_value: null,
            version,
          }
      slot.pending = { ...slot.pending, [k]: item }
      const t = timers.get(key)
      if (t) window.clearTimeout(t)
      timers.set(
        key,
        window.setTimeout(() => {
          timers.delete(key)
          void this.flush(key)
        }, 450),
      )
    },

    async flush(key: string, opts: { force?: boolean } = {}): Promise<void> {
      const running = inflightFlush.get(key)
      if (running) return running
      const slot = this.slots[key]
      if (!slot || !Object.keys(slot.pending).length) return
      const snapshot = { ...slot.pending }
      slot.saving = true
      const p = (async () => {
        try {
          const resp = await api.put<PageView>(
            `${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}/cells`,
            { items: Object.values(snapshot), force: Boolean(opts.force) },
          )
          slot.data = resp
          const next = { ...slot.pending }
          for (const k of Object.keys(snapshot)) {
            // 提交期间用户又改了同一格：保留新的 pending，不要被覆盖
            if (next[k] === snapshot[k]) delete next[k]
          }
          slot.pending = next
          slot.conflict = null
          slot.error = null
        } catch (e) {
          if (e instanceof ApiError && e.code === 'STALE_VERSION') {
            // 乐观锁冲突：整批未落库，保留 pending 让用户选「刷新」或「覆盖」
            slot.conflict = e.conflicts
            slot.error = e.message
          } else {
            slot.error = e instanceof Error ? e.message : '保存失败'
            // 权限/审批锁写等错误同样保留 pending，用户可切换用户或版本后再保存
            if (e instanceof ApiError && (e.code === 'REVISION_LOCKED' || e.code === 'FORBIDDEN')) {
              void this.loadRevisions(key)
            }
          }
        } finally {
          slot.saving = false
          inflightFlush.delete(key)
        }
      })()
      inflightFlush.set(key, p)
      return p
    },

    /** 冲突后：放弃本地改动，拉服务器最新 */
    async resolveConflictRefresh(key: string): Promise<void> {
      const slot = this.slots[key]
      if (!slot) return
      slot.pending = {}
      slot.conflict = null
      slot.error = null
      this.writeStop(key, null)
      await this.loadSlot(key)
    },

    /** 冲突后：用我的值强制覆盖（force=true） */
    async resolveConflictForce(key: string): Promise<void> {
      const slot = this.slots[key]
      if (!slot) return
      await this.flush(key, { force: true })
    },

    async loadSlot(key: string, opts: { revision?: string } = {}): Promise<void> {
      const slot = this.slots[key]
      slot.loading = true
      try {
        const params = new URLSearchParams()
        if (opts.revision) params.set('revision', opts.revision)
        const qs = params.toString()
        slot.data = await api.get<PageView>(
          `${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}${qs ? `?${qs}` : ''}`,
        )
        slot.pending = {}
        slot.conflict = null
        slot.error = null
      } catch (e) {
        // 停靠的历史版失效（被回滚/删库）时回退到当前版，不留白屏
        if (opts.revision && opts.revision !== 'current') {
          this.writeStop(key, null)
          slot.loading = false
          return this.loadSlot(key)
        }
        slot.error = e instanceof Error ? e.message : '加载失败'
      } finally {
        slot.loading = false
      }
    },

    async loadRevisions(key: string): Promise<void> {
      const slot = this.slots[key]
      try {
        slot.revisions = await api.get<Revision[]>(`${basePath(slot.kind, slot.scopeId)}/revisions`)
      } catch {
        slot.revisions = []
      }
    },

    /** 切版本查看：历史版只读，纯内存视图，不动活表 */
    async switchRevision(key: string, revisionId: string | null): Promise<void> {
      if (Object.keys(this.slots[key].pending).length) await this.flush(key)
      this.writeStop(key, revisionId)
      await this.loadSlot(key, { revision: revisionId ?? 'current' })
    },

    /** 首次进入：恢复上次停靠的版本（失效自动回退）；并预取版本列表供审批条使用 */
    async boot(key: string): Promise<void> {
      await this.loadRevisions(key)
      const stop = this.readStop(key)
      if (stop) await this.loadSlot(key, { revision: stop })
      else await this.loadSlot(key)
    },

    /** 重新拉当前工作版 + 版本列表（提交/撤销/通过/驳回/恢复后调用） */
    async reloadCurrent(key: string): Promise<void> {
      this.writeStop(key, null)
      await Promise.all([this.loadSlot(key), this.loadRevisions(key)])
    },

    /** 提交审批：草稿 → pending_review；对象是当前草稿（即使正在看历史版） */
    async submit(key: string, payload: { reason?: string | null; comment?: string | null } = {}): Promise<void> {
      const slot = this.slots[key]
      if (!slot) return
      if (Object.keys(slot.pending).length) await this.flush(key)
      if (slot.conflict) throw new ApiError(409, '还有未处理的保存冲突，先解决冲突再提交审批', { code: 'STALE_VERSION' })
      const rev = slot.revisions.find((r) => r.status === 'draft') ?? (slot.data?.revision.status === 'draft' ? slot.data.revision : null)
      if (!rev) throw new ApiError(400, '当前没有可提交的草稿', null)
      await api.post(`/revisions/${rev.id}/submit`, {
        reason: payload.reason?.trim() || null,
        comment: payload.comment?.trim() || null,
      })
      await this.reloadCurrent(key)
    },

    /** 撤销提交：pending_review → draft */
    async cancelSubmit(key: string): Promise<void> {
      const slot = this.slots[key]
      if (!slot) return
      const rev =
        slot.revisions.find((r) => r.status === 'pending_review') ??
        (slot.data?.revision.status === 'pending_review' ? slot.data.revision : null)
      if (!rev) throw new ApiError(400, '当前没有审批中的版本', null)
      await api.post(`/revisions/${rev.id}/cancel`)
      await this.reloadCurrent(key)
    },

    /** 恢复历史版：把已发布历史版的值写回当前草稿（覆盖草稿内容） */
    async restore(key: string, fromRevisionId: string): Promise<void> {
      const slot = this.slots[key]
      if (!slot) return
      const draft = slot.revisions.find((r) => r.status === 'draft')
      if (!draft) throw new ApiError(409, '当前没有草稿可恢复（需先开启新版本）', null)
      await api.post(`/revisions/${draft.id}/restore`, { from_revision_id: fromRevisionId })
      await this.reloadCurrent(key)
    },

    /** 管理员直接发布（普通用户走 submit → approve） */
    async publish(key: string, reason?: string): Promise<void> {
      const slot = this.slots[key]
      const rev = slot.data?.revision
      if (!rev) return
      await this.flush(key)
      await api.post(`/revisions/${rev.id}/publish`, { reason: reason ?? null })
      // 后端发布后会自动克隆下一版草稿，无需再调 /draft
      await this.reloadCurrent(key)
    },

    async openDraft(key: string): Promise<void> {
      const slot = this.slots[key]
      const rev = slot.data?.revision
      if (!rev) return
      await api.post(`/revisions/${rev.id}/draft`)
      await this.reloadCurrent(key)
    },

    /** 引用开发策划：传版本 id 钉住，传 null 跟随最新已发布 */
    async pin(key: string, refRevisionId: string | null): Promise<void> {
      const slot = this.slots[key]
      await api.put(`${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}/pin`, {
        ref_revision_id: refRevisionId,
      })
      const viewing = slot.data?.revision.id
      await this.loadSlot(key, viewing ? { revision: viewing } : {})
    },

    async saveSources(key: string, sources: SourceIn[]): Promise<void> {
      const slot = this.slots[key]
      await this.flush(key)
      slot.data = await api.put<PageView>(`${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}/sources`, sources)
    },

    /** 表单值：一次提交本页改过的格子，后端按逻辑域 form_key upsert */
    async saveForm(key: string, items: FormValueIn[]): Promise<void> {
      if (!items.length) return
      const slot = this.slots[key]
      slot.saving = true
      try {
        slot.data = await api.put<PageView>(`${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}/form`, { items })
        slot.error = null
      } catch (e) {
        if (e instanceof ApiError && e.code === 'STALE_VERSION') slot.conflict = e.conflicts
        slot.error = e instanceof Error ? e.message : '保存失败'
        throw e
      } finally {
        slot.saving = false
      }
    },

    async bdsFill(key: string): Promise<{ updated: number }> {
      const slot = this.slots[key]
      const res = await api.post<{ updated: number }>(
        `${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}/bds-fill`,
      )
      await this.loadSlot(key)
      return res
    },

    async addNote(key: string, note: { note_type: string; panel_key?: string; row_id?: string; content: string }) {
      const slot = this.slots[key]
      await api.post(`${basePath(slot.kind, slot.scopeId)}/pages/${slot.pageKey}/notes`, {
        page_key: slot.pageKey,
        ...note,
      })
      await this.loadSlot(key)
    },
  },
})