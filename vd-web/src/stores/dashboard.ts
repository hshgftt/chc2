import { defineStore } from 'pinia'
import { api } from '@/api/client'

export interface DashboardRow {
  project_id: string
  project_code: string
  project_name: string
  sub_project_id: string
  sub_project_name: string
  platform_id: string | null
  platform_name: string | null
  perf_manager: string | null
  brand: string | null
  sales_region: string | null
  drive_type: string | null
  energy_type: string | null
  steering_type: string | null
  rear_steer_type: string | null
  suspension: string | null
  damper_config: string | null
  spring_config: string | null
  tire_config: string | null
  milestones: Record<string, string | null>
  platform_docs_version: string | null
  doc_warning: boolean
}

/** 车型看板：rows 全部由后端实时派生，这里只做加载与前端筛选 */
export const useDashboardStore = defineStore('dashboard', {
  state: () => ({
    rows: [] as DashboardRow[],
    loading: true,
    loaded: false,
  }),
  actions: {
    async load(force = false) {
      if (this.loaded && !force) return
      this.loading = true
      try {
        const res = await api.get<{ rows: DashboardRow[] }>('/dashboard')
        this.rows = res.rows
        this.loaded = true
      } finally {
        this.loading = false
      }
    },
  },
})