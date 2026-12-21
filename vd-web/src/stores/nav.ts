import { defineStore } from 'pinia'
import { api } from '@/api/client'
import type { PlanningView, ProjectSummary } from '@/api/types'

export interface PlatformRow {
  id: string
  code: string
  name: string
  draft_rev_no: number | null
  published_rev_no: number | null
}

/** 平台开发的三级目录：每个平台固定 8 个页面（与《最新需求说明》一致） */
export const PLATFORM_PAGES = [
  { key: 'platform-basic', label: '基本信息' },
  { key: 'platform-target', label: '平台目标' },
  { key: 'platform-system-parts', label: '系统&零部件性能目标' },
  { key: 'platform-sim-basic', label: '基础性能仿真设计' },
  { key: 'platform-sim-ext', label: '拓展性能仿真设计' },
  { key: 'platform-virtual-tuning', label: '虚拟调校' },
  { key: 'platform-real-vehicle', label: '实车验证' },
  { key: 'platform-docs', label: '体系文件' },
]

export const pageLabel = (key: string) => PLATFORM_PAGES.find((p) => p.key === key)?.label ?? '页面'

/**
 * 左侧目录树数据 + 名字缓存（面包屑用）。
 * 目录树与面包屑、各页面共用一份，避免各自请求 /platforms、/projects。
 */
export const useNavStore = defineStore('nav', {
  state: () => ({
    platforms: [] as PlatformRow[],
    projects: [] as ProjectSummary[],
    /** projectId → 子项目列表（展开项目时懒加载） */
    subs: {} as Record<string, Array<{ id: string; name: string }>>,
    names: {
      platforms: {} as Record<string, string>,
      projects: {} as Record<string, string>,
      subs: {} as Record<string, string>,
    },
    loaded: false,
  }),
  actions: {
    async load() {
      const [platforms, projects] = await Promise.all([
        api.get<PlatformRow[]>('/platforms'),
        api.get<ProjectSummary[]>('/projects'),
      ])
      this.platforms = platforms
      this.projects = projects
      for (const p of platforms) this.names.platforms[p.id] = p.name
      for (const p of projects) this.names.projects[p.id] = `${p.code} ${p.name}`
      this.loaded = true
    },
    async reloadProjects() {
      this.projects = await api.get<ProjectSummary[]>('/projects')
      for (const p of this.projects) this.names.projects[p.id] = `${p.code} ${p.name}`
    },
    async ensureSubs(projectId: string, force = false) {
      if (this.subs[projectId] && !force) return this.subs[projectId]
      const view = await api.get<PlanningView>(`/projects/${projectId}/planning`)
      this.subs[projectId] = view.sub_projects.map((s) => ({ id: s.id, name: s.name }))
      for (const s of view.sub_projects) this.names.subs[s.id] = s.name
      return this.subs[projectId]
    },
    recordSub(id: string, name: string) {
      this.names.subs[id] = name
    },
  },
})