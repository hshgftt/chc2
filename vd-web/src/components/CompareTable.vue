<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import type { Panel } from '@/api/types'
import type { PageContext } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'

const props = defineProps<{ panel: Panel; ctx: PageContext }>()
const toast = useToast()

interface CompareMetric {
  key: string
  label: string
  unit?: string
  better?: 'min' | 'max' | 'balance' | 'none'
}

const metrics = computed<CompareMetric[]>(() => props.panel.meta?.metrics ?? [])
const values = computed<Record<string, number | null>>(() => props.panel.meta?.values ?? {})
const advantage = computed<Record<string, { code: string | null; note: string }>>(
  () => props.panel.meta?.advantage ?? {},
)
const platformDim = computed(() => props.panel.meta?.platform_dim ?? 'platform')
const section = computed(() => props.panel.meta?.form_section ?? 'vehicle_basic')
const readonly = computed(() => !props.ctx.editable.value)

/** 平台方案列手填：改完点保存，按表单值写库（不是指标行，所以不走 cells） */
const draft = reactive<Record<string, string>>({})
function reset() {
  Object.keys(draft).forEach((k) => delete draft[k])
  for (const m of metrics.value) {
    const v = values.value[`${m.key}|${platformDim.value}`]
    draft[m.key] = v === null || v === undefined ? '' : String(v)
  }
}
watch(() => props.panel, reset, { immediate: true, deep: false })

const dirty = computed(() =>
  metrics.value
    .map((m) => m.key)
    .filter((k) => {
      const v = values.value[`${k}|${platformDim.value}`]
      return (draft[k] ?? '') !== (v === null || v === undefined ? '' : String(v))
    }),
)

async function save() {
  if (!dirty.value.length) return
  await props.ctx.saveForm(
    dirty.value.map((key) => ({
      page_key: props.ctx.data.value?.page_key ?? '',
      section_key: section.value,
      field_key: key,
      value_text: draft[key] === '' ? null : draft[key],
    })),
  )
  toast.push('平台方案已保存', 'ok')
}

const fmt = (v: number | null | undefined) => (v === null || v === undefined ? '—' : Number.isInteger(v) ? String(v) : v.toFixed(1))
const advClass = (code: string | null) => (code === 'better' ? 'ok' : code === 'worse' ? 'bad' : code === 'even' ? 'warn' : 'gray')
const advLabel = (code: string | null) => (code === 'better' ? '优' : code === 'worse' ? '劣' : code === 'even' ? '持平' : '—')
</script>

<template>
  <div class="card flush">
    <div class="panel-head">
      <h3>{{ panel.label }}</h3>
      <span v-if="dirty.length" class="badge warn">{{ dirty.length }} 项待保存</span>
      <div class="spacer" />
      <span v-if="readonly" class="badge gray">只读版本</span>
      <button v-else class="btn sm" :disabled="!dirty.length || ctx.saving.value" @click="save">保存平台方案</button>
    </div>
    <p v-if="panel.hint" class="hint">{{ panel.hint }}</p>
    <div class="table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th class="sticky-col" style="min-width: 170px">项目</th>
            <th v-for="col in panel.columns" :key="col.dim_key" class="cell">
              {{ col.label }}
              <div class="small" style="font-weight: 400; color: #99a2b0">
                {{ col.role === 'base' ? '基础车' : col.role === 'core' ? '核心竞品' : col.role === 'market' ? '市场竞品' : col.role === 'other' ? '其他竞品' : '平台方案' }}
              </div>
            </th>
            <th style="width: 110px">优劣势</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in metrics" :key="m.key">
            <td class="sticky-col row-head">
              {{ m.label }}<span v-if="m.unit" class="small muted">（{{ m.unit }}）</span>
            </td>
            <td v-for="col in panel.columns" :key="col.dim_key" class="cell">
              <input
                v-if="col.dim_key === platformDim"
                v-model="draft[m.key]"
                class="mini-input"
                :readonly="readonly"
                inputmode="decimal"
              />
              <span v-else>{{ fmt(values[`${m.key}|${col.dim_key}`]) }}</span>
            </td>
            <td>
              <span class="badge" :class="advClass(advantage[m.key]?.code)">{{ advLabel(advantage[m.key]?.code) }}</span>
              <div class="small muted">{{ advantage[m.key]?.note }}</div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>