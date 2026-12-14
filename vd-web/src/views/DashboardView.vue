<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/api/client'

interface DashboardRow {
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

const rows = ref<DashboardRow[]>([])
const loading = ref(true)
const keyword = ref('')
const brandFilter = ref('')
const platformFilter = ref('')

const brandOptions = computed(() => Array.from(new Set(rows.value.map((r) => r.brand).filter(Boolean))) as string[])
const platformOptions = computed(
  () => Array.from(new Set(rows.value.map((r) => r.platform_name).filter(Boolean))) as string[],
)

const filtered = computed(() =>
  rows.value.filter((r) => {
    if (brandFilter.value && r.brand !== brandFilter.value) return false
    if (platformFilter.value && r.platform_name !== platformFilter.value) return false
    if (!keyword.value) return true
    const text = `${r.project_code}${r.project_name}${r.sub_project_name}${r.platform_name ?? ''}`
    return text.toLowerCase().includes(keyword.value.toLowerCase())
  }),
)

const warningCount = computed(() => filtered.value.filter((r) => r.doc_warning).length)

const STAGE_KEYS = ['style_plan', 'a_data', 'b_data', 's0_trial', 's1_trial', 'sop']
const STAGE_LABEL: Record<string, string> = {
  style_plan: '造型',
  a_data: 'A版',
  b_data: 'B版',
  s0_trial: 'S0',
  s1_trial: 'S1',
  sop: 'SOP',
}

onMounted(async () => {
  try {
    const res = await api.get<{ rows: DashboardRow[] }>('/dashboard')
    rows.value = res.rows
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="page">
    <div class="page-head">
      <h1>车型看板</h1>
      <span class="badge">{{ filtered.length }} 个子项目</span>
      <span v-if="warningCount" class="badge bad">{{ warningCount }} 个体系文件未生成</span>
      <span class="small muted">字段全部从各项目实时派生，不单独维护一张汇总表</span>
    </div>

    <div class="card">
      <div class="hstack wrap" style="gap: 10px">
        <input v-model="keyword" class="mini-input" style="width: 200px" placeholder="搜代号 / 项目 / 平台" />
        <select v-model="brandFilter" style="width: 140px">
          <option value="">全部品牌</option>
          <option v-for="b in brandOptions" :key="b" :value="b">{{ b }}</option>
        </select>
        <select v-model="platformFilter" style="width: 140px">
          <option value="">全部平台</option>
          <option v-for="p in platformOptions" :key="p" :value="p">{{ p }}</option>
        </select>
        <div class="spacer" />
        <span class="small muted">点任意一行进入该项目的开发策划</span>
      </div>
    </div>

    <div v-if="loading" class="card">加载中…</div>

    <div v-else class="card flush">
      <div class="table-wrap">
        <table class="grid">
          <thead>
            <tr>
              <th class="sticky-col" style="min-width: 130px">车型代号</th>
              <th style="min-width: 110px">车系</th>
              <th>性能主管</th>
              <th>品牌</th>
              <th>平台</th>
              <th>销售地区</th>
              <th>驱动</th>
              <th>能源</th>
              <th style="min-width: 190px">悬架方案</th>
              <th style="min-width: 110px">减振器配置</th>
              <th style="min-width: 150px">弹簧配置</th>
              <th style="min-width: 150px">轮胎配置</th>
              <th>转向系统</th>
              <th>后转</th>
              <th v-for="k in STAGE_KEYS" :key="k" style="min-width: 88px">{{ STAGE_LABEL[k] }}</th>
              <th style="min-width: 110px">体系文件</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="r in filtered"
              :key="r.sub_project_id"
              :class="{ 'row-warn': r.doc_warning }"
              style="cursor: pointer"
              @click="$router.push(`/p/${r.project_id}/planning`)"
            >
              <td class="sticky-col row-head">
                {{ r.project_code }}
                <div class="small muted">{{ r.project_name }}</div>
              </td>
              <td>{{ r.sub_project_name }}</td>
              <td>{{ r.perf_manager ?? '—' }}</td>
              <td>{{ r.brand ?? '—' }}</td>
              <td>{{ r.platform_name ?? '—' }}</td>
              <td>{{ r.sales_region ?? '—' }}</td>
              <td>{{ r.drive_type ?? '—' }}</td>
              <td>{{ r.energy_type ?? '—' }}</td>
              <td class="small">{{ r.suspension ?? '—' }}</td>
              <td class="small">{{ r.damper_config ?? '—' }}</td>
              <td class="small">{{ r.spring_config ?? '—' }}</td>
              <td class="small">{{ r.tire_config ?? '—' }}</td>
              <td>{{ r.steering_type ?? '—' }}</td>
              <td>{{ r.rear_steer_type ?? '—' }}</td>
              <td v-for="k in STAGE_KEYS" :key="k" class="small">
                {{ r.milestones[k] ?? '—' }}
              </td>
              <td>
                <span v-if="r.doc_warning" class="badge bad">未生成</span>
                <span v-else class="badge ok">{{ r.platform_docs_version }}</span>
              </td>
            </tr>
            <tr v-if="!filtered.length">
              <td colspan="21" class="muted small" style="text-align: center; padding: 24px">
                没有匹配的项目
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>