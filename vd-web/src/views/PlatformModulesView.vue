<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { usePageView } from '@/composables/usePageView'
import RevisionBar from '@/components/RevisionBar.vue'
import PanelTable from '@/components/PanelTable.vue'
import FieldSettings from '@/components/FieldSettings.vue'

const props = defineProps<{ subId: string }>()
const ctx = usePageView({ kind: 'sub', id: () => props.subId }, 'platform-modules')

const page = computed(() => ctx.data.value)
const panels = computed(() => page.value?.panels ?? [])
const settingsFor = ref<string | null>(null)

onMounted(() => {
  void ctx.load()
  void ctx.loadRevisions()
})
</script>

<template>
  <div class="page">
    <div class="page-head">
      <h1>{{ page?.title ?? '平台模块' }}</h1>
      <span class="sub">{{ page?.sub_project?.name }}</span>
      <div class="spacer" style="flex: 1" />
      <span class="small muted">这一页演示：字段名全部来自平台结构接口，代码里没有硬编码一个衬套</span>
    </div>

    <div v-if="ctx.loading.value" class="card empty-state">加载中…</div>

    <template v-else-if="page">
      <RevisionBar :ctx="ctx" scope-label="平台模块" />
      <div class="vstack">
        <PanelTable v-for="panel in panels" :key="panel.key" :panel="panel" :ctx="ctx" />
      </div>

      <div class="card">
        <div class="hstack wrap">
          <h2>字段设置</h2>
          <span class="small muted">覆盖显示名 / 补录接口没有的字段</span>
          <div class="spacer" style="flex: 1" />
          <button
            v-for="panel in panels"
            :key="panel.key"
            class="btn sm"
            :disabled="!panel.module_key"
            @click="settingsFor = panel.module_key ?? null"
          >
            {{ panel.label }}
          </button>
        </div>
      </div>
    </template>

    <div v-else class="card empty-state">{{ ctx.error.value ?? '没有数据' }}</div>

    <FieldSettings
      v-if="settingsFor"
      :module-key="settingsFor"
      @close="settingsFor = null"
      @changed="ctx.load()"
    />
  </div>
</template>