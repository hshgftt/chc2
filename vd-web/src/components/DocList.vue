<script setup lang="ts">
import { computed } from 'vue'
import type { Panel } from '@/api/types'
import { pageLabel } from '@/composables/useNavNames'

const props = defineProps<{ panel: Panel }>()

interface DocItem {
  code: string
  label: string
  source_page: string | null
  status: 'ready' | 'missing'
  version: string | null
  generated_at: string | null
}

const items = computed<DocItem[]>(() => props.panel.meta?.items ?? [])
const version = computed<string | null>(() => props.panel.meta?.version ?? null)
const readyCount = computed(() => items.value.filter((i) => i.status === 'ready').length)
</script>

<template>
  <div class="card flush">
    <div class="panel-head">
      <h3>{{ panel.label }}</h3>
      <span class="tag">{{ readyCount }}/{{ items.length }} 可导出</span>
      <span v-if="version" class="tag mono">{{ version }}</span>
      <div class="spacer" />
      <span v-if="!version" class="badge bad">平台尚未发布版本，体系文件未生成</span>
    </div>
    <div class="table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th class="sticky-col" style="min-width: 200px">文件</th>
            <th>数据来源</th>
            <th style="width: 120px">状态</th>
            <th style="width: 120px">版本</th>
            <th style="width: 170px">生成时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="it in items" :key="it.code">
            <td class="sticky-col row-head">{{ it.label }}</td>
            <td class="small muted">
              {{ it.source_page ? pageLabel(it.source_page) : '自动汇总（目标 + 设计验证报告）' }}
            </td>
            <td>
              <span class="badge" :class="it.status === 'ready' ? 'ok' : 'bad'">
                {{ it.status === 'ready' ? '已生成' : '未生成' }}
              </span>
            </td>
            <td class="small">{{ it.version ?? '—' }}</td>
            <td class="small muted">{{ it.generated_at ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>