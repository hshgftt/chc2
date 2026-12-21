import { defineStore } from 'pinia'
import { api, ApiError } from '@/api/client'
import type { Checklist, PlanningView, Revision, Scheme, SubProject, TuningPlan } from '@/api/types'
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
  }),
  getters: {
    editable: (s) => s.view?.revision.status === 'draft',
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
      await this.loadRevisions()
      const stop = readStop()
      await this.load(stop ?? 'current')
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

    async publish() {
      const rev = this.view?.revision
      if (!rev) return
      const reason = rev.rev_no > 1 ? window.prompt('升版原因（第 2 版起必填）') ?? '' : ''
      if (rev.rev_no > 1 && !reason.trim()) return
      try {
        await api.post(`/revisions/${rev.id}/publish`, { reason: reason.trim() || null })
        // 升版即归档 + 克隆出下一版草稿，跟"信息变更只能升版"的习惯一致
        await api.post(`/revisions/${rev.id}/draft`)
        writeStop(null)
        await this.load()
        await this.loadRevisions()
        useMetaStore().invalidateProjectRevisions(this.projectId)
        useToastStore().push('已升版：上一版归档，新草稿已就绪')
      } catch (e) {
        useToastStore().push(errText(e, '发布失败'), 'err')
      }
    },

    async openDraft() {
      const rev = this.view?.revision
      if (!rev) return
      try {
        await api.post(`/revisions/${rev.id}/draft`)
        writeStop(null)
        await this.load()
        await this.loadRevisions()
        useMetaStore().invalidateProjectRevisions(this.projectId)
        useToastStore().push('已开新草稿')
      } catch (e) {
        useToastStore().push(errText(e, '操作失败'), 'err')
      }
    },
  },
})