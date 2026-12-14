<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '@/api/client'
import type { Vehicle } from '@/api/types'
import { usePageView } from '@/composables/usePageView'
import RevisionBar from '@/components/RevisionBar.vue'
import PanelTable from '@/components/PanelTable.vue'
import FormPanel from '@/components/FormPanel.vue'
import CompareTable from '@/components/CompareTable.vue'
import DocList from '@/components/DocList.vue'
import SourcePicker from '@/components/SourcePicker.vue'

const props = defineProps<{ platformId: string; pageKey: string }>()

const ctx = usePageView({ kind: 'platform', id: () => props.platformId }, props.pageKey)
const page = computed(() => ctx.data.value)
const vehicles = ref<Vehicle[]>([])

async function boot() {
  // boot 会恢复本页上次停靠的版本（历史版只读），失效自动回退当前版
  await ctx.boot()
  if (!vehicles.value.length) vehicles.value = await api.get<Vehicle[]>('/vehicles')
}

onMounted(boot)
// 同一个路由组件在 8 个页面间切换，参数变了要重新拉，不能只靠挂载
watch(() => [props.platformId, props.pageKey], boot)

const isEmptyTable = (panel: { rows: unknown[]; fields: unknown[] }) =>
  panel.rows.length === 0 && panel.fields.length === 0

/** 接口没下发行的模块不占正文位置，收进底部折叠区，页面主体只留真有数据的部分 */
const isBlankModule = (panel: { layout: string; rows: unknown[]; fields: unknown[] }) =>
  (panel.layout === 'metric_by_dim' || panel.layout === 'field_by_dim') && isEmptyTable(panel)

const bodyPanels = computed(() => (page.value?.panels ?? []).filter((p) => !isBlankModule(p)))
const blankModules = computed(() => (page.value?.panels ?? []).filter((p) => isBlankModule(p)))
</script>

<template>
  <section class="page">
    <div class="page-head">
      <h1>{{ page?.title ?? '平台开发' }}</h1>
      <span class="badge">{{ page?.platform?.name ?? '' }}</span>
      <span class="small muted">平台下的 8 个页面共享一条平台版本轨</span>
    </div>

    <div v-if="ctx.loading.value" class="card">加载中…</div>

    <template v-else-if="page">
      <RevisionBar :ctx="ctx" scope-label="平台开发" />

      <template v-for="panel in bodyPanels" :key="panel.key">
        <FormPanel v-if="panel.layout === 'form'" :panel="panel" :ctx="ctx" />
        <CompareTable v-else-if="panel.layout === 'vehicle_compare'" :panel="panel" :ctx="ctx" />
        <DocList v-else-if="panel.layout === 'docs'" :panel="panel" />
        <SourcePicker
          v-else-if="panel.layout === 'sources'"
          :ctx="ctx"
          :vehicles="vehicles"
          :title="panel.label"
          :hint="panel.hint ?? undefined"
        />
        <PanelTable
          v-else-if="panel.layout === 'metric_by_dim' || panel.layout === 'field_by_dim'"
          :panel="panel"
          :ctx="ctx"
        />
        <div v-else class="card">
          <div class="panel-head"><h3>{{ panel.label }}</h3><span class="badge gray">保留入口</span></div>
          <p class="hint">{{ panel.hint }}</p>
        </div>
      </template>

      <details v-if="blankModules.length" class="card">
        <summary class="panel-head" style="cursor: pointer">
          <h3>接口暂未下发行的模块（{{ blankModules.length }}）</h3>
          <span class="badge gray">结构驱动</span>
        </summary>
        <p class="hint">
          这些模块的平台结构接口里还没有行数据，接口同步后自动出现，前端与表结构都不用改。
        </p>
        <div class="badge-row">
          <span v-for="m in blankModules" :key="m.key" class="badge gray">{{ m.label }}</span>
        </div>
      </details>
    </template>

    <div v-else class="card">加载失败：{{ ctx.error.value }}</div>
  </section>
</template>