<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ApiError } from '@/api/client'
import { usePageView } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'
import { useMetaStore } from '@/stores/meta'
import { useNavStore } from '@/stores/nav'
import RevisionBar from '@/components/RevisionBar.vue'
import SourcePicker from '@/components/SourcePicker.vue'
import PanelTable from '@/components/PanelTable.vue'

const props = defineProps<{ subId: string }>()
const ctx = usePageView({ kind: 'sub', id: () => props.subId }, 'target-definition')
const toast = useToast()
const meta = useMetaStore()
const nav = useNavStore()

// 面包屑要显示子项目名，这里把名字登记到 nav store 的名字缓存
watch(
  () => ctx.data.value?.sub_project,
  (sp) => {
    if (sp) nav.recordSub(sp.id, sp.name)
  },
  { immediate: true },
)

const vehicles = computed(() => meta.vehicles)
const noteText = ref('')
const bdsBusy = ref(false)

const page = computed(() => ctx.data.value)
const panels = computed(() => (page.value?.panels ?? []).filter((p) => p.layout !== 'sources'))
const derived = computed(() => page.value?.project_derived ?? {})
const derivedItems = computed(() => [
  { label: '轴距', value: derived.value.wheelbase_mm, unit: 'mm' },
  { label: '轮距', value: derived.value.track_width_text, unit: '' },
  { label: '质心高', value: derived.value.cg_height_mm, unit: 'mm' },
  { label: '前轴荷(半载)', value: derived.value.front_axle_load_half_kg, unit: 'kg' },
  { label: '后轴荷(半载)', value: derived.value.rear_axle_load_half_kg, unit: 'kg' },
  { label: '设计质量(半载)', value: derived.value.design_mass_half_kg, unit: 'kg' },
])
const hasDerived = computed(() => derivedItems.value.some((d) => d.value !== null && d.value !== undefined && d.value !== ''))

async function fillBds() {
  bdsBusy.value = true
  try {
    const res = await ctx.bdsFill()
    toast.push(`BDS 已按质心高 ${derived.value.cg_height_mm ?? '-'} mm 重算，写入 ${res?.updated ?? 0} 条`)
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : 'BDS 计算失败', 'err')
  } finally {
    bdsBusy.value = false
  }
}

async function saveNote() {
  if (!noteText.value.trim()) return
  try {
    await ctx.addNote({ note_type: 'summary', content: noteText.value.trim() })
    noteText.value = ''
    toast.push('备注已保存')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '保存失败', 'err')
  }
}

onMounted(async () => {
  await Promise.all([ctx.boot(), meta.loadVehicles()])
})

const projectId = computed(() => page.value?.sub_project?.project_id ?? null)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <h1>{{ page?.title ?? '目标定义' }}</h1>
      <span class="sub">{{ page?.sub_project?.name }}</span>
    </div>

    <div v-if="ctx.loading.value" class="card empty-state">加载中…</div>

    <template v-else-if="page">
      <RevisionBar :ctx="ctx" scope-label="目标定义" :project-id="projectId" />

      <!-- 本项目派生值：来自开发策划，只读 -->
      <div class="card">
        <div class="hstack" style="margin-bottom: 10px">
          <h2>本项目输入（引用开发策划）</h2>
          <span class="small muted">只读；改动请去开发策划，目标页只消费</span>
          <div class="spacer" style="flex: 1" />
          <button class="btn sm" :disabled="!ctx.editable.value || bdsBusy" @click="fillBds">
            {{ bdsBusy ? '计算中…' : '按质心高重算 BDS' }}
          </button>
        </div>
        <div class="form-grid">
          <div v-for="d in derivedItems" :key="d.label" class="field">
            <label>{{ d.label }}<span v-if="d.unit" class="muted">（{{ d.unit }}）</span></label>
            <div class="mono" style="font-size: 13.5px">{{ d.value ?? '—' }}</div>
          </div>
        </div>
        <div v-if="!hasDerived" class="small muted" style="margin-top: 8px">
          开发策划里还没填整车参数，BDS 无法计算（质心高为空）。
        </div>
      </div>

      <SourcePicker :ctx="ctx" :vehicles="vehicles" />

      <PanelTable v-for="panel in panels" :key="panel.key" :panel="panel" :ctx="ctx" />

      <!-- 页面备注 -->
      <div class="card">
        <h2 style="margin-bottom: 10px">页面备注</h2>
        <div v-if="page.notes.length" class="vstack" style="margin-bottom: 12px">
          <div v-for="n in page.notes" :key="n.id" class="small" style="padding: 8px 10px; background: #fafbfd; border-radius: 7px">
            <span class="tag">{{ n.note_type }}</span>
            <span style="margin-left: 6px">{{ n.content }}</span>
          </div>
        </div>
        <div class="hstack" style="align-items: flex-start">
          <textarea v-model="noteText" class="textarea" placeholder="记录本版的输入来源、口径说明…" :disabled="!ctx.editable.value" />
          <button class="btn primary" :disabled="!ctx.editable.value" @click="saveNote">添加</button>
        </div>
      </div>
    </template>

    <div v-else class="card empty-state">{{ ctx.error.value ?? '没有数据' }}</div>
  </div>
</template>