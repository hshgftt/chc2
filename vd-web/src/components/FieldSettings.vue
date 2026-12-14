<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, ApiError } from '@/api/client'
import type { FieldDef } from '@/api/types'
import { useToast } from '@/composables/useToast'

const props = defineProps<{ moduleKey: string }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'changed'): void }>()
const toast = useToast()

const fields = ref<FieldDef[]>([])
const editing = ref<Record<string, { label: string; unit: string }>>({})
const newField = ref({ field_key: '', label: '', unit: '' })

async function load() {
  fields.value = await api.get<FieldDef[]>(`/structures/${props.moduleKey}/fields`)
}

function startEdit(f: FieldDef) {
  editing.value = { ...editing.value, [f.field_key]: { label: f.label, unit: f.unit ?? '' } }
}

async function saveEdit(f: FieldDef) {
  const draft = editing.value[f.field_key]
  if (!draft) return
  try {
    await api.patch(`/structures/${props.moduleKey}/fields/${f.field_key}`, {
      label: draft.label || null,
      unit: draft.unit || null,
    })
    const next = { ...editing.value }
    delete next[f.field_key]
    editing.value = next
    await load()
    emit('changed')
    toast.push('已覆盖显示名/单位，接口再同步也不会冲掉')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '保存失败', 'err')
  }
}

async function addLocal() {
  if (!newField.value.field_key || !newField.value.label) {
    toast.push('字段 key 与中文名都要填', 'err')
    return
  }
  try {
    await api.post('/structures/fields', {
      module_key: props.moduleKey,
      field_key: newField.value.field_key,
      label: newField.value.label,
      unit: newField.value.unit || null,
      value_type: 'number',
    })
    newField.value = { field_key: '', label: '', unit: '' }
    await load()
    emit('changed')
    toast.push('已补录本地字段')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '补录失败', 'err')
  }
}

onMounted(load)
</script>

<template>
  <div class="mask" @click.self="emit('close')">
    <div class="modal">
      <div class="modal-head">
        字段设置 · <span class="mono">{{ moduleKey }}</span>
      </div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          接口给的字段只能覆盖显示名与单位（auto_label 永远是基线）；接口没有的字段可以本地补录，同步时不会被删。
        </p>
        <table class="grid">
          <thead>
            <tr><th>字段</th><th>显示名</th><th>单位</th><th>来源</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="f in fields" :key="f.field_key">
              <td class="mono small">{{ f.field_key }}</td>
              <td>
                <input
                  v-if="editing[f.field_key]"
                  v-model="editing[f.field_key].label"
                  class="input"
                  style="height: 26px"
                />
                <span v-else>{{ f.label }}</span>
              </td>
              <td>
                <input
                  v-if="editing[f.field_key]"
                  v-model="editing[f.field_key].unit"
                  class="input"
                  style="height: 26px; width: 74px"
                />
                <span v-else class="small muted">{{ f.unit ?? '—' }}</span>
              </td>
              <td><span class="tag" :class="{ local: f.source === 'local' }">{{ f.source === 'local' ? '本地' : '接口' }}</span></td>
              <td>
                <button v-if="!editing[f.field_key]" class="btn sm ghost" @click="startEdit(f)">改</button>
                <button v-else class="btn sm" @click="saveEdit(f)">存</button>
              </td>
            </tr>
          </tbody>
        </table>

        <div class="divider" />
        <div class="hstack wrap" style="gap: 8px">
          <input v-model="newField.field_key" class="input" style="width: 130px; height: 28px" placeholder="字段 key" />
          <input v-model="newField.label" class="input" style="width: 110px; height: 28px" placeholder="中文名" />
          <input v-model="newField.unit" class="input" style="width: 78px; height: 28px" placeholder="单位" />
          <button class="btn sm primary" @click="addLocal">补录字段</button>
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="emit('close')">关闭</button>
      </div>
    </div>
  </div>
</template>