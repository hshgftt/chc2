import { defineStore } from 'pinia'
import { api } from '@/api/client'
import type { Brand, Catalog, Platform, ProjectSummary, Revision, Scheme, Vehicle } from '@/api/types'

/** 同一资源的并发请求去重：多个页面同时要 vehicles / catalog，只发一次 */
const inflight = new Map<string, Promise<unknown>>()
function once<T>(key: string, fn: () => Promise<T>): Promise<T> {
  const running = inflight.get(key)
  if (running) return running as Promise<T>
  const p = fn().finally(() => inflight.delete(key))
  inflight.set(key, p)
  return p
}

/**
 * 主数据 / 字典 / 常量缓存。
 *
 * 这些数据整个会话里几乎不变（品牌、平台、竞品车型、体系常量、悬架方案），
 * 放 Pinia 里一次加载、全站共享，切页面不再重复请求。
 */
export const useMetaStore = defineStore('meta', {
  state: () => ({
    catalog: null as Catalog | null,
    brands: [] as Brand[],
    platforms: [] as Platform[],
    vehicles: [] as Vehicle[],
    schemesByPlatform: {} as Record<string, Scheme[]>,
    /** 项目开发策划版本列表（目标定义页「引用开发策划」下拉用），按 projectId 缓存 */
    projectRevisions: {} as Record<string, Revision[]>,
  }),
  actions: {
    async loadCatalog(): Promise<Catalog> {
      if (!this.catalog) this.catalog = await once('catalog', () => api.get<Catalog>('/meta/catalog'))
      return this.catalog
    },
    async loadBrands(): Promise<Brand[]> {
      if (!this.brands.length) this.brands = await once('brands', () => api.get<Brand[]>('/brands'))
      return this.brands
    },
    async loadPlatforms(): Promise<Platform[]> {
      if (!this.platforms.length) this.platforms = await once('platforms', () => api.get<Platform[]>('/platforms'))
      return this.platforms
    },
    async loadVehicles(): Promise<Vehicle[]> {
      if (!this.vehicles.length) this.vehicles = await once('vehicles', () => api.get<Vehicle[]>('/vehicles'))
      return this.vehicles
    },
    async loadSchemes(platformId: string): Promise<Scheme[]> {
      if (!this.schemesByPlatform[platformId]) {
        this.schemesByPlatform[platformId] = await once(`schemes:${platformId}`, () =>
          api.get<Scheme[]>(`/platforms/${platformId}/schemes`),
        )
      }
      return this.schemesByPlatform[platformId]
    },
    async loadProjectRevisions(projectId: string, force = false): Promise<Revision[]> {
      if (force || !this.projectRevisions[projectId]) {
        this.projectRevisions[projectId] = await api.get<Revision[]>(`/projects/${projectId}/revisions`)
      }
      return this.projectRevisions[projectId]
    },
    invalidateProjectRevisions(projectId: string) {
      delete this.projectRevisions[projectId]
    },
    /** 新建项目 / 平台列表变动后让缓存失效 */
    clearPlatforms() {
      this.platforms = []
    },
  },
})