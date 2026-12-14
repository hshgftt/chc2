<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { toasts } from '@/composables/useToast'
import { navNames, pageLabel } from '@/composables/useNavNames'
import NavTree from '@/components/NavTree.vue'

const route = useRoute()

/** 面包屑按目录树口径推导：一级 / 二级 / 三级 */
const crumbs = computed(() => {
  const r = route.name
  const pid = String(route.params.platformId ?? '')
  const projId = String(route.params.projectId ?? '')
  const subId = String(route.params.subId ?? '')
  if (r === 'dashboard') return [{ label: '车型看板' }, { label: '项目信息汇总' }]
  if (r === 'platform-page')
    return [
      { label: '平台开发' },
      { label: navNames.platforms[pid] ?? '平台' },
      { label: pageLabel(String(route.params.pageKey ?? '')) },
    ]
  if (r === 'planning')
    return [{ label: '车型开发' }, { label: navNames.projects[projId] ?? '项目' }, { label: '开发策划' }]
  if (r === 'target')
    return [
      { label: '车型开发' },
      { label: '目标定义' },
      { label: navNames.subs[subId] ?? '子项目' },
    ]
  if (r === 'projects') return [{ label: '车型开发' }, { label: '项目列表' }]
  return [{ label: 'VD' }]
})
</script>

<template>
  <header class="topbar">
    <div class="logo">VD<span>·</span>项目管理系统</div>
    <nav class="crumbs">
      <template v-for="(c, i) in crumbs" :key="i">
        <span v-if="i > 0">/</span>
        <span>{{ c.label }}</span>
      </template>
    </nav>
    <div class="spacer" />
    <router-link class="small" to="/projects">新建/管理项目</router-link>
    <span class="small muted">工号 10000（开发期假登录）</span>
  </header>

  <div class="shell">
    <NavTree />
    <main class="content">
      <router-view v-slot="{ Component }">
        <!-- 平台 8 个页面共用同一个路由组件，换页必须重挂，否则状态机还停在上一页 -->
        <component :is="Component" :key="route.fullPath" />
      </router-view>
    </main>
  </div>

  <div class="toasts">
    <div v-for="t in toasts" :key="t.id" class="toast" :class="t.kind">{{ t.text }}</div>
  </div>
</template>