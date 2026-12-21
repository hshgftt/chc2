import { defineStore } from 'pinia'
import { api, ApiError } from '@/api/client'
import type { Checklist, Permissions, PlanningView, Revision, Scheme, SubProject, TuningPlan } from '@/api/types'
import { useApprovalStore } from './approval'
import { useMetaStore } from './meta'
import { useNavStore } from './nav'
import { useToastStore } from './toast'

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback)

function stopKey() {
  return `vd.stopRev:${window.location.pathname}`
}
function readStop(): string | null {
  try {
    return window.localStorage.getItem(stopKey())
  } catch {
    return null
  }
}
function writeStop(id: string | null) {
  try {
    if (id) window.localStorage.setItem(stopKey(), id)
    else window.localStorage.removeItem(stopKey())
  } catch {
    /* 隐私模式忽略 */
  }
}

/**
 * 开发策划页状态：整页一条版本轨（项目 scope），5 个内容板块共用一个 store。
 * 编辑中的本地草稿（profile / params / subForm）和正在看的版本一起放这里，
 * 组件只负责渲染与事件转发。
 */
export const usePlanningStore = defineStore('planning', {
  state: () => ({
    projectId: '',
    view: null as PlanningView | null,
    loading: true,
    revisions: [] as Revision[],
    activeSubId: '',
    profile: {} as Record<string, any>,
    directions: [] as string[],
    params: {} as Record<string, string | number | null>,
    subForm: { name: '', platform_id: '', front_scheme_id: '', rear_scheme_id: '' },
    sameSource: '',
    newSubName: '',
    /** 当前用户在本项目作用域的权限（GET /permissions?scope_type=project） */
    perm: null as Permissions | null,
  }),
  getters: {
    /** 可编辑 = 当前查看的是草稿 且 当前用户有该项目（或下属域）的编辑权限 */
    editable: (s) => s.view?.revision.status === 'draft' && Boolean(s.perm?.can_edit),
    isHistory: (s) => s.view?.revision.status === 'published',
    isPendingReview: (s) => s.view?.revision.status === 'pending_review',
    canSubmit(): boolean {
      return Boolean(this.perm?.can_edit) && Boolean(this.perm?.can_submit)
    },
    canApprove: (s) => Boolean(s.perm?.can_approve),
    isAdmin: (s) => Boolean(s.perm?.is_admin),
    actorId: (s) => s.perm?.user_id ?? '',
    activeSub(s): SubProject | null {
      return s.view?.sub_projects.find((x) => x.id === s.activeSubId) ?? s.view?.sub_projects[0] ?? null
    },
    canAssumeSame: (s) => (s.view?.sub_projects.length ?? 0) > 1,
    /** 主数据里的悬架方案（按项目所属平台从 meta store 取，一次加载全站复用） */
    schemes(): Scheme[] {
      const pid = this.view?.project.platform_id
      return pid ? (useMetaStore().schemesByPlatform[pid] ?? []) : []
    },
  },
  actions: {
    apply(v: PlanningView) {
      this.view = v
      if (!this.activeSubId || !v.sub_projects.some((s) => s.id === this.activeSubId)) {
        this.activeSubId = v.sub_projects[0]?.id ?? ''
      }
      this.profile = { ...(v.profile ?? {}) }
      this.directions = [...(v.profile?.perf_improve_directions ?? [])]
      this.loadSubDraft()
    },

    loadSubDraft() {
      const sub = this.activeSub
      if (!sub) return
      this.params = { ...(sub.vehicle_param ?? {}) }
      this.subForm = {
        name: sub.name,
        platform_id: sub.platform_id ?? '',
        front_scheme_id: sub.front_scheme_id ?? '',
        rear_scheme_id: sub.rear_scheme_id ?? '',
      }
      this.sameSource = this.view?.sub_projects.find((s) => s.id !== sub.id)?.id ?? ''
    },

    async boot(projectId: string) {
      if (this.projectId !== projectId) {
        // 换项目：先清掉上一个项目的内容，避免串页
        this.view = null
        this.activeSubId = ''
        this.loading = true
      }
      this.projectId = projectId
      await Promise.all([this.loadRevisions(), this.loadPermissions()])
      const stop = readStop()
      await this.load(stop ?? 'current')
      await this.syncApproval()
    },

    /** 拉当前用户在本项目的权限（切项目 / 切用户 / 提交后调用） */
    async loadPermissions(force = false): Promise<void> {
      if (!force && this.perm) return
      try {
        this.perm = await api.get<Permissions>(
          `/permissions?scope_type=project&scope_id=${encodeURIComponent(this.projectId)}`,
        )
      } catch {
        this.perm = null
      }
    },

    /** 同步本作用域最新待审批单 + 待我审批数量 */
    async syncApproval(): Promise<void> {
      const store = useApprovalStore()
      await store.loadPending('project', this.projectId, true)
      await store.loadTodo()
    },

    /** 写操作统一守卫：只读版本 / 审批中 / 无编辑权限直接拦住（后端也会 403/409 兜底） */
    guardEditable(): boolean {
      if (this.editable) return true
      const msg = this.isPendingReview
        ? '已提交审批，审批通过或撤销前不可修改'
        : this.isHistory
          ? '历史版只读，请回到当前版编辑'
          : '当前账号在该项目没有编辑权限'
      useToastStore().push(msg, 'err')
      return false
    },

    async load(revision?: string | null): Promise<void> {
      this.loading = true
      const meta = useMetaStore()
      try {
        const qs = revision && revision !== 'current' ? `?revision=${encodeURIComponent(revision)}` : ''
        const [planning] = await Promise.all([
          api.get<PlanningView>(`/projects/${this.projectId}/planning${qs}`),
          meta.loadCatalog(),
          meta.loadBrands(),
          meta.loadPlatforms(),
        ])
        // 方案列表属于主数据，平台确定后拉一次就够，切历史版不用重复拉（meta store 缓存）
        const platformId = planning.project.platform_id
        if (platformId) await meta.loadSchemes(platformId)
        this.apply(planning)
      } catch (e) {
        // 停靠的历史版不存在（比如库重建），回退当前版而不是停在错误页
        if (revision && revision !== 'current') {
          writeStop(null)
          return this.load()
        }
        useToastStore().push(errText(e, '加载失败'), 'err')
      } finally {
        this.loading = false
      }
    },

    async reload() {
      const v = await api.get<PlanningView>(`/projects/${this.projectId}/planning`)
      this.apply(v)
    },

    /* ------------------------------------------------------------ 项目级 */
    async saveProfile() {
      if (!this.guardEditable()) return
      try {
        const body: Record<string, unknown> = { ...this.profile, perf_improve_directions: this.directions }
        delete body.id
        const v = await api.patch<PlanningView>(`/projects/${this.projectId}/planning`, body)
        this.apply(v)
        useToastStore().push('项目信息已保存')
      } catch (e) {
        useToastStore().push(errText(e, '保存失败'), 'err')
      }
    },

    toggleDirection(code: string) {
      this.directions = this.directions.includes(code)
        ? this.directions.filter((d) => d !== code)
        : [...this.directions, code]
    },

    /* ------------------------------------------------------------ 子项目 */
    async saveSub() {
      if (!this.guardEditable()) return
      const sub = this.activeSub
      if (!sub) return
      try {
        const v = await api.put<PlanningView>(
          `/projects/${this.projectId}/planning/sub-projects/${sub.id}`,
          {
            name: this.subForm.name,
            platform_id: this.subForm.platform_id || null,
            seq: sub.seq,
            front_scheme_id: this.subForm.front_scheme_id || null,
            rear_scheme_id: this.subForm.rear_scheme_id || null,
          },
        )
        this.apply(v)
        const nav = useNavStore()
        nav.recordSub(sub.id, this.subForm.name)
        if (nav.subs[this.projectId]) await nav.ensureSubs(this.projectId, true)
        useToastStore().push('子项目已保存')
      } catch (e) {
        useToastStore().push(errText(e, '保存失败'), 'err')
      }
    },

    async addSub() {
      if (!this.guardEditable()) return
      const name = this.newSubName.trim()
      if (!name) return
      try {
        const res = await api.post<{ sub_project_id: string }>(
          `/projects/${this.projectId}/planning/sub-projects`,
          { name, platform_id: null, seq: this.view?.sub_projects.length ?? 0 },
        )
        await this.reload()
        this.activeSubId = res.sub_project_id
        this.newSubName = ''
        this.loadSubDraft()
        const nav = useNavStore()
        nav.recordSub(res.sub_project_id, name)
        if (nav.subs[this.projectId]) await nav.ensureSubs(this.projectId, true)
        useToastStore().push(`已添加子项目 ${name}，20 项阶段矩阵与 10 个节点已铺好`)
      } catch (e) {
        useToastStore().push(errText(e, '添加失败'), 'err')
      }
    },

    switchSub(id: string) {
      this.activeSubId = id
      this.loadSubDraft()
    },

    async saveParams(body: Record<string, unknown>) {
      if (!this.guardEditable()) return
      const sub = this.activeSub
      if (!sub) return
      try {
        const v = await api.put<PlanningView>(
          `/projects/${this.projectId}/planning/sub-projects/${sub.id}/vehicle-param`,
          body,
        )
        this.apply(v)
        useToastStore().push('整车参数已保存，目标页的目标输入随之更新')
      } catch (e) {
        useToastStore().push(errText(e, '保存失败'), 'err')
      }
    },

    onParamInput(key: string, raw: string, kind: 'num' | 'text') {
      this.params = { ...this.params, [key]: raw === '' ? null : kind === 'num' ? Number(raw) : raw }
    },

    /* ------------------------------------------------------------ 调校策划 */
    async ensurePlans() {
      if (!this.guardEditable()) return
      const sub = this.activeSub
      const domains = useMetaStore().catalog?.tuning_domains ?? []
      if (!sub || !domains.length) return
      try {
        for (const [idx, d] of domains.entries()) {
          if (sub.tuning_plans.find((p) => p.domain === d.code)) continue
          await api.post(`/projects/${this.projectId}/planning/sub-projects/${sub.id}/tuning-plans`, {
            domain: d.code,
            seq: idx,
          })
        }
        await this.reload()
        useToastStore().push('已生成四个领域的策划行')
      } catch (e) {
        useToastStore().push(errText(e, '生成失败'), 'err')
      }
    },

    async patchPlan(plan: TuningPlan, patch: Record<string, unknown>) {
      if (!this.guardEditable()) return
      try {
        const v = await api.patch<PlanningView>(`/projects/${this.projectId}/planning/tuning-plans/${plan.id}`, {
          domain: plan.domain,
          seq: plan.seq,
          ...patch,
        })
        this.apply(v)
      } catch (e) {
        useToastStore().push(errText(e, '保存失败'), 'err')
      }
    },

    async patchDetail(plan: TuningPlan, key: string, raw: string) {
      const detail = { ...(plan.detail ?? {}), [key]: raw || null }
      await this.patchPlan(plan, { detail })
    },

    /* ------------------------------------------------------------ 阶段矩阵 */
    async setState(sub: SubProject, kind: 'work_stage' | 'process_control', stageCode: string | undefined, code: string, state: string | null) {
      if (!this.guardEditable()) return
      const cl = sub.checklists.find((c) => c.kind === kind && (stageCode === undefined || c.stage_code === stageCode))
      if (!cl) return
      try {
        await api.put(`/planning/checklists/${cl.id}/items/${code}`, {
          state: state || null,
          ref_sub_project_id: state === 'same' ? this.sameSource || null : null,
        })
        await this.reload()
      } catch (err) {
        useToastStore().push(errText(err, '保存失败'), 'err')
      }
    },

    async assumeSameAll() {
      if (!this.guardEditable()) return
      const sub = this.activeSub
      const codes = (useMetaStore().catalog?.work_stage_items ?? []).map((i) => i.code)
      if (!sub || !this.sameSource) {
        useToastStore().push('先选来源子项目', 'err')
        return
      }
      const cl: Checklist | undefined = sub.checklists.find((c) => c.kind === 'work_stage')
      if (!cl) return
      try {
        const res = await api.post<{ updated: number }>(`/planning/checklists/${cl.id}/assume-same`, {
          item_codes: codes,
          source_sub_project_id: this.sameSource,
        })
        await this.reload()
        useToastStore().push(`整表视同完成，更新 ${res.updated} 项`)
      } catch (e) {
        useToastStore().push(errText(e, '操作失败'), 'err')
      }
    },

    /* ------------------------------------------------------------ 节点 */
    async patchMilestone(sub: SubProject, node: string, patch: Record<string, unknown>) {
      if (!this.guardEditable()) return
      try {
        await api.put(`/projects/${this.projectId}/planning/sub-projects/${sub.id}/milestones/${node}`, patch)
        await this.reload()
      } catch (e) {
        useToastStore().push(errText(e, '保存失败'), 'err')
      }
    },

    async onMilestoneState(sub: SubProject, node: string, state: string | null) {
      const current = sub.milestones.find((m) => m.node_code === node) ?? null
      await this.patchMilestone(sub, node, {
        state: state || null,
        date_value: state === 'date' ? current?.date_value ?? null : null,
        ref_sub_project_id: state === 'same' ? this.sameSource || null : null,
      })
    },

    async onMilestoneDate(sub: SubProject, node: string, value: string | null) {
      await this.patchMilestone(sub, node, { state: value ? 'date' : null, date_value: value })
    },

    /* ------------------------------------------------------------ 版本 */
    async loadRevisions() {
      try {
        this.revisions = await api.get<Revision[]>(`/projects/${this.projectId}/revisions`)
      } catch {
        this.revisions = []
      }
    },

    async onPickVersion(value: string) {
      const target = value === 'current' ? null : value
      writeStop(target)
      await this.load(target ?? 'current')
    },

    async backToCurrent() {
      writeStop(null)
      await this.load('current')
    },

    /** 以下动作完成后统一刷新：当前版 + 版本列表 + 权限 + 待审批单 */
    async refreshAfterAction(): Promise<void> {
      writeStop(null)
      await this.load('current')
      await Promise.all([this.loadRevisions(), this.loadPermissions(true)])
      await this.syncApproval()
      useMetaStore().invalidateProjectRevisions(this.projectId)
    },

    /** 提交审批：草稿 → pending_review（第 2 版起 reason 必填，后端校验） */
    async submit(payload: { reason?: string | null; comment?: string | null } = {}): Promise<void> {
      const draft = this.revisions.find((r) => r.status === 'draft') ?? this.view?.revision
      if (!draft || draft.status !== 'draft') {
        useToastStore().push('当前没有可提交的草稿', 'err')
        return
      }
      try {
        await api.post(`/revisions/${draft.id}/submit`, {
          reason: payload.reason?.trim() || null,
          comment: payload.comment?.trim() || null,
        })
        await this.refreshAfterAction()
        useToastStore().push('已提交审批，版本锁定等待审批')
      } catch (e) {
        useToastStore().push(errText(e, '提交审批失败'), 'err')
      }
    },

    /** 撤销提交（提交人本人或管理员）→ 退回草稿 */
    async cancelSubmit(): Promise<void> {
      const rev = this.revisions.find((r) => r.status === 'pending_review') ?? this.view?.revision
      if (!rev || rev.status !== 'pending_review') return
      try {
        await api.post(`/revisions/${rev.id}/cancel`)
        await this.refreshAfterAction()
        useToastStore().push('已撤销提交，版本退回草稿')
      } catch (e) {
        useToastStore().push(errText(e, '撤销提交失败'), 'err')
      }
    },

    /** 把某个已发布历史版恢复写回当前草稿（覆盖草稿内容） */
    async restore(fromRevisionId: string): Promise<void> {
      const draft = this.revisions.find((r) => r.status === 'draft')
      if (!draft) {
        useToastStore().push('当前没有草稿可恢复（需先开新版本）', 'err')
        return
      }
      try {
        await api.post(`/revisions/${draft.id}/restore`, { from_revision_id: fromRevisionId })
        await this.refreshAfterAction()
        useToastStore().push('已把历史版内容恢复到当前草稿')
      } catch (e) {
        useToastStore().push(errText(e, '恢复失败'), 'err')
      }
    },

    /** 管理员直接发布（普通用户走提交审批）；发布后后端自动克隆下一版草稿 */
    async publish(reason?: string | null): Promise<void> {
      const rev = this.view?.revision
      if (!rev) return
      if (rev.rev_no > 1 && !(reason ?? '').trim()) {
        useToastStore().push('第 2 版起发布必须填写升版原因', 'err')
        return
      }
      try {
        await api.post(`/revisions/${rev.id}/publish`, { reason: (reason ?? '').trim() || null })
        await this.refreshAfterAction()
        useToastStore().push('已发布：上一版归档，新草稿已就绪')
      } catch (e) {
        useToastStore().push(errText(e, '发布失败'), 'err')
      }
    },

    async openDraft() {
      const rev = this.view?.revision
      if (!rev) return
      try {
        await api.post(`/revisions/${rev.id}/draft`)
        await this.refreshAfterAction()
        useToastStore().push('已开新草稿')
      } catch (e) {
        useToastStore().push(errText(e, '操作失败'), 'err')
      }
    },
  },
})