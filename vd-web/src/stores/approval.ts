import { defineStore } from 'pinia'
import { api } from '@/api/client'
import type { Approval, ApprovalDecisionResult } from '@/api/types'

async function loadApprovals(params: Record<string, string | boolean | number | undefined>): Promise<Approval[]> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '' || v === false) continue
    qs.set(k, String(v))
  }
  const res = await api.get<{ items: Approval[] }>(`/approvals${qs.toString() ? `?${qs}` : ''}`)
  return res.items
}

/**
 * 审批中心（Pinia）：
 * - todo：待我审批（pending 且我能审批且不是我提交的）；
 * - pendingByScope：某个作用域当前待处理的审批单（页面版本条要展示提交人 / 能否裁决）；
 * - approve / reject / cancel 只是调接口，调用方拿到结果后自己决定怎么刷新页面数据。
 */
export const useApprovalStore = defineStore('approval', {
  state: () => ({
    todo: [] as Approval[],
    mine: [] as Approval[],
    all: [] as Approval[],
    loading: false,
    /** `${scope_type}:${scope_id}` → 最新 pending 审批单 */
    pendingByScope: {} as Record<string, Approval | null>,
  }),
  getters: {
    todoCount: (s) => s.todo.length,
  },
  actions: {
    async loadTodo(): Promise<void> {
      try {
        this.todo = await loadApprovals({ todo: true, limit: 100 })
      } catch {
        this.todo = []
      }
    },
    async loadMine(): Promise<void> {
      this.mine = await loadApprovals({ mine: true, limit: 100 })
    },
    async loadAll(status = ''): Promise<void> {
      this.all = await loadApprovals({ status: status || undefined, limit: 200 })
    },
    async loadPending(scopeType: string, scopeId: string, force = false): Promise<Approval | null> {
      const key = `${scopeType}:${scopeId}`
      if (!force && key in this.pendingByScope) return this.pendingByScope[key]
      try {
        const items = await loadApprovals({ scope_type: scopeType, scope_id: scopeId, status: 'pending' })
        const latest = items[0] ?? null
        this.pendingByScope = { ...this.pendingByScope, [key]: latest }
        return latest
      } catch {
        return this.pendingByScope[key] ?? null
      }
    },
    async approve(approvalId: string, comment?: string | null): Promise<ApprovalDecisionResult> {
      const res = await api.post<ApprovalDecisionResult>(`/approvals/${approvalId}/approve`, {
        comment: comment?.trim() || null,
      })
      this.invalidate()
      return res
    },
    async reject(approvalId: string, comment: string): Promise<ApprovalDecisionResult> {
      const res = await api.post<ApprovalDecisionResult>(`/approvals/${approvalId}/reject`, { comment })
      this.invalidate()
      return res
    },
    invalidate() {
      this.pendingByScope = {}
    },
    reset() {
      this.todo = []
      this.mine = []
      this.all = []
      this.pendingByScope = {}
    },
  },
})