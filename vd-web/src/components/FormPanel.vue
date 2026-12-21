<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import type { FormField, Panel } from '@/api/types'
import type { PageContext } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'

const props = defineProps<{ panel: Panel; ctx: PageContext }>()
const toast = useToast()

const fields = computed<FormField[]>(() => props.panel.meta?.fields ?? [])
const sectionKey = computed<string>(() => props.panel.meta?.section_key ?? '')
const readonly = computed(() => !props.ctx.editable.value)

/** 本地草稿：只有点保存才写库，避免每敲一个字就发请求 */
const draft = reactive<Record<string, string>>({})
const baseline = ref<Record<string, string>>({})

function reset() {
  const values: Record<string, string | null> = props.panel.meta?.values ?? {}
  const next: Record<string, string> = {}
  for (const f of fields.value) next[f.field_key] = values[f.field_key] ?? ''
  Object.keys(draft).forEach((k) => delete draft[k])
  Object.assign(draft, next)
  baseline.value = { ...next }
}

watch(() => props.panel, reset, { immediate: true, deep: false })

const dirtyKeys = computed(() =>
  fields.value.map((f) => f.field_key).filter((k) => (draft[k] ?? '') !== (baseline.value[k] ?? '')),
)

async function save() {
  if (!dirtyKeys.value.length) return
  try {
    await props.ctx.saveForm(
      dirtyKeys.value.map((key) => ({
        page_key: props.ctx.data.value?.page_key ?? '',
        section_key: sectionKey.value,
        field_key: key,
        value_text: draft[key] === '' ? null : draft[key],
      })),
    )
    toast.push('已保存', 'ok')
    reset()
  } catch (e) {
    toast.push(e instanceof Error ? e.message : '保存失败', 'err')
  }
}
</script>

<template>
  <div class="card">
    <div class="panel-head">
      <h3>{{ panel.label }}</h3>
      <span v-if="dirtyKeys.length" class="badge warn">{{ dirtyKeys.length }} 项待保存</span>
      <div class="spacer" />
      <span v-if="readonly" class="badge gray">只读版本</span>
      <button v-else class="btn sm" :disabled="!dirtyKeys.length || ctx.saving.value" @click="save">保存</button>
    </div>
    <p v-if="panel.hint" class="hint">{{ panel.hint }}</p>
    <div class="form-grid">
      <div v-for="f in fields" :key="f.field_key" class="form-row" :class="{ wide: f.form === 'textarea' }">
        <label>{{ f.label }}<span v-if="f.unit" class="small muted">（{{ f.unit }}）</span></label>
        <select
          v-if="f.form === 'select'"
          v-model="draft[f.field_key]"
          :disabled="readonly || f.readonly"
        >
          <option value="">— 未选 —</option>
          <option v-for="o in f.options" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
        <textarea
          v-else-if="f.form === 'textarea'"
          v-model="draft[f.field_key]"
          :readonly="readonly || f.readonly"
          :placeholder="f.placeholder ?? ''"
          rows="2"
        />
        <input
          v-else
          v-model="draft[f.field_key]"
          :type="f.form === 'date' ? 'date' : 'text'"
          :readonly="readonly || f.readonly"
          :placeholder="f.placeholder ?? ''"
        />
      </div>
    </div>
  </div>
</template>