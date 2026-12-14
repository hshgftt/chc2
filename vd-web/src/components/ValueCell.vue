<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import type { Cell, ValueForm } from '@/api/types'
import { FORM_OPTIONS, formatCell, formFieldLabels, fromCell, toCell } from '@/utils/format'

const props = defineProps<{
  cell: Cell | null
  unit?: string | null
  readonly?: boolean
  pending?: boolean
}>()

const emit = defineEmits<{ (e: 'save', cell: Cell | null): void }>()

const root = ref<HTMLElement | null>(null)
const inputA = ref<HTMLInputElement | null>(null)
const open = ref(false)
const form = ref<ValueForm>('plain')
const a = ref('')
const b = ref('')
const text = ref('')

const text$ = computed(() => formatCell(props.cell, props.unit))
const labels = computed(() => formFieldLabels(form.value))
const isText = computed(() => form.value === 'text')

function begin() {
  if (props.readonly) return
  const init = fromCell(props.cell)
  form.value = init.form
  a.value = init.a
  b.value = init.b
  text.value = init.text
  open.value = true
  document.addEventListener('mousedown', onOutside, true)
  void nextTick(() => inputA.value?.focus())
}

function close() {
  open.value = false
  document.removeEventListener('mousedown', onOutside, true)
}

function commit() {
  if (!open.value) return
  emit('save', toCell(form.value, a.value, b.value, text.value))
  close()
}

function clear() {
  emit('save', null)
  close()
}

function onOutside(e: MouseEvent) {
  if (!root.value?.contains(e.target as Node)) commit()
}

function onKey(e: KeyboardEvent) {
  if (e.key === 'Enter') commit()
  if (e.key === 'Escape') close()
}

onBeforeUnmount(() => document.removeEventListener('mousedown', onOutside, true))
</script>

<template>
  <div ref="root" class="value-cell" :class="{ readonly, active: open }" @click="begin">
    <template v-if="!open">
      <span v-if="text$">{{ text$ }}</span>
      <span v-else class="empty">—</span>
      <span v-if="pending" class="pending-dot" title="待保存" />
    </template>

    <div v-else class="cell-editor" @click.stop @mousedown.stop>
      <div class="hint">目标形式决定比较口径，选错会导致判定不一致</div>
      <div class="row">
        <select v-model="form" class="select" style="height: 28px">
          <option v-for="o in FORM_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>
      </div>
      <div v-if="isText" class="row">
        <input v-model="text" class="input" placeholder="文本" @keydown="onKey" />
      </div>
      <div v-else class="row">
        <input ref="inputA" v-model="a" class="input" :placeholder="labels?.[0]" @keydown="onKey" />
        <input v-if="labels?.[1]" v-model="b" class="input" :placeholder="labels[1]" @keydown="onKey" />
        <span v-if="unit" class="small muted">{{ unit }}</span>
      </div>
      <div class="row" style="justify-content: flex-end">
        <button class="btn sm ghost" @click="clear">清空</button>
        <button class="btn sm" @click="close">取消</button>
        <button class="btn sm primary" @click="commit">确定</button>
      </div>
    </div>
  </div>
</template>