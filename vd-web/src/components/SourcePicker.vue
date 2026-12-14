<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { SourceIn, Vehicle } from '@/api/types'
import type { PageContext } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'
import { ApiError } from '@/api/client'

const props = defineProps<{ ctx: PageContext; vehicles: Vehicle[]; title?: string; hint?: string }>()
const toast = useToast()

const ROLE_META: Array<{ role: SourceIn['role']; label: string; single: boolean }> = [
  { role: 'base', label: '基础车', single: true },
  { role: 'base_other', label: '其他基础车', single: false },
  { role: 'core', label: '核心竞品', single: true },
  { role: 'market', label: '市场竞品', single: false },
  { role: 'other', label: '其他竞品', single: false },
]

const draft = ref<SourceIn[]>([])

/** 来源是业务数据：这里改的是"选了哪些车、各自什么角色"，不是列宽列序 */
function reset() {
  const flat: SourceIn[] = []
  const sources = props.ctx.data.value?.sources ?? {}
  for (const [role, items] of Object.entries(sources)) {
    for (const it of items) flat.push({ role: role as SourceIn['role'], seq: it.seq, vehicle_id: it.vehicle_id ?? null })
  }
  draft.value = flat
}

watch(() => props.ctx.data.value?.revision.id, reset, { immediate: true })

const rowsOf = (role: SourceIn['role']) => draft.value.filter((s) => s.role === role)

function add(role: SourceIn['role'], single: boolean) {
  const list = rowsOf(role)
  draft.value.push({ role, seq: single ? 1 : list.length + 1, vehicle_id: null })
}

function remove(index: number) {
  draft.value.splice(index, 1)
}

function renumber() {
  const counts: Record<string, number> = {}
  for (const s of draft.value) {
    counts[s.role] = (counts[s.role] ?? 0) + 1
    s.seq = counts[s.role]
  }
}

const canEdit = computed(() => props.ctx.editable.value)
const dirty = computed(() => draft.value.some((s) => !s.vehicle_id))

async function save() {
  if (dirty.value) {
    toast.push('每行都要选一台车', 'err')
    return
  }
  renumber()
  try {
    await props.ctx.saveSources(draft.value)
    toast.push('车型来源已更新，列已重排')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '保存失败', 'err')
  }
}
</script>

<template>
  <div class="card">
    <div class="hstack" style="margin-bottom: 12px">
      <h2>{{ title ?? '车型风格定义与市场定位' }}</h2>
      <span class="small muted">{{ hint ?? '选哪些车对标、谁是基础车，随版本冻结' }}</span>
      <div class="spacer" style="flex: 1" />
      <button class="btn sm" :disabled="!canEdit" @click="reset">还原</button>
      <button class="btn sm primary" :disabled="!canEdit" @click="save">保存来源</button>
    </div>

    <div class="vstack">
      <div v-for="meta in ROLE_META" :key="meta.role" class="hstack wrap" style="gap: 10px">
        <span class="badge" style="min-width: 84px; justify-content: center">{{ meta.label }}</span>
        <div v-for="(s, i) in rowsOf(meta.role)" :key="`${meta.role}-${i}`" class="hstack" style="gap: 4px">
          <select v-model="s.vehicle_id" class="select" style="width: 232px; height: 28px" :disabled="!canEdit">
            <option :value="null">选择车型…</option>
            <option v-for="v in vehicles" :key="v.id" :value="v.id">{{ v.full_name }}</option>
          </select>
          <button class="btn sm ghost" :disabled="!canEdit" title="移除" @click="remove(draft.indexOf(s))">✕</button>
        </div>
        <button
          class="btn sm ghost"
          :disabled="!canEdit || (meta.single && rowsOf(meta.role).length >= 1)"
          @click="add(meta.role, meta.single)"
        >
          + 添加
        </button>
      </div>
    </div>
  </div>
</template>