<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@/api/client'
import type { PlanningView, ProjectSummary } from '@/api/types'
import { PLATFORM_PAGES, navNames } from '@/composables/useNavNames'

interface PlatformRow {
  id: string
  code: string
  name: string
  draft_rev_no: number | null
  published_rev_no: number | null
}

const route = useRoute()
const platforms = ref<PlatformRow[]>([])
const projects = ref<ProjectSummary[]>([])
const subs = ref<Record<string, Array<{ id: string; name: string }>>>({})
const openPlatform = ref<string | null>(null)
const openProject = ref<string | null>(null)
const openTop = ref<Record<string, boolean>>({ dashboard: true, platform: true, project: true })

const toggleTop = (key: string) => (openTop.value[key] = !openTop.value[key])

async function loadProjects() {
  projects.value = await api.get<ProjectSummary[]>('/projects')
  for (const p of projects.value) navNames.projects[p.id] = `${p.code} ${p.name}`
}

async function toggleProject(id: string) {
  openProject.value = openProject.value === id ? null : id
  if (!subs.value[id]) {
    const view = await api.get<PlanningView>(`/projects/${id}/planning`)
    subs.value[id] = view.sub_projects.map((s) => ({ id: s.id, name: s.name }))
    for (const s of view.sub_projects) navNames.subs[s.id] = s.name
  }
}

const isPlatformActive = (id: string) => route.params.platformId === id
const isProjectActive = (id: string) => route.params.projectId === id

onMounted(async () => {
  platforms.value = await api.get<PlatformRow[]>('/platforms')
  for (const p of platforms.value) navNames.platforms[p.id] = p.name
  await loadProjects()
  if (route.params.platformId) openPlatform.value = String(route.params.platformId)
  if (route.params.projectId) {
    openProject.value = String(route.params.projectId)
    await toggleProject(String(route.params.projectId))
    openProject.value = String(route.params.projectId)
  }
})
</script>

<template>
  <aside class="sidenav">
    <!-- 一级：车型看板 -->
    <div class="nav-group">
      <button class="nav-l1" :class="{ on: route.name === 'dashboard' }" @click="toggleTop('dashboard')">
        <span class="caret">{{ openTop.dashboard ? '▾' : '▸' }}</span>车型看板
      </button>
      <div v-show="openTop.dashboard" class="nav-l2">
        <router-link to="/dashboard" :class="{ on: route.name === 'dashboard' }">项目信息汇总</router-link>
      </div>
    </div>

    <!-- 一级：平台开发 → 平台 → 8 页 -->
    <div class="nav-group">
      <button class="nav-l1" @click="toggleTop('platform')">
        <span class="caret">{{ openTop.platform ? '▾' : '▸' }}</span>平台开发
      </button>
      <div v-show="openTop.platform" class="nav-l2">
        <div v-for="p in platforms" :key="p.id" class="nav-branch">
          <button
            class="nav-l2-btn"
            :class="{ on: isPlatformActive(p.id) }"
            @click="openPlatform = openPlatform === p.id ? null : p.id"
          >
            <span class="caret">{{ openPlatform === p.id ? '▾' : '▸' }}</span>{{ p.name }}
            <span v-if="p.published_rev_no" class="tag tiny">V{{ p.published_rev_no }}</span>
            <span v-else-if="p.draft_rev_no" class="tag tiny warn">草稿 V{{ p.draft_rev_no }}</span>
          </button>
          <div v-show="openPlatform === p.id" class="nav-l3">
            <router-link
              v-for="page in PLATFORM_PAGES"
              :key="page.key"
              :to="`/platform/${p.id}/${page.key}`"
              :class="{ on: route.params.platformId === p.id && route.params.pageKey === page.key }"
            >
              {{ page.label }}
            </router-link>
          </div>
        </div>
      </div>
    </div>

    <!-- 一级：车型开发 → 项目 → 开发策划 / 目标定义 -->
    <div class="nav-group">
      <button class="nav-l1" @click="toggleTop('project')">
        <span class="caret">{{ openTop.project ? '▾' : '▸' }}</span>车型开发
      </button>
      <div v-show="openTop.project" class="nav-l2">
        <div v-for="pr in projects" :key="pr.id" class="nav-branch">
          <button class="nav-l2-btn" :class="{ on: isProjectActive(pr.id) }" @click="toggleProject(pr.id)">
            <span class="caret">{{ openProject === pr.id ? '▾' : '▸' }}</span>{{ pr.code }}
            <span class="tag tiny">{{ pr.name }}</span>
          </button>
          <div v-show="openProject === pr.id" class="nav-l3">
            <router-link
              :to="`/p/${pr.id}/planning`"
              :class="{ on: route.name === 'planning' && isProjectActive(pr.id) }"
            >
              开发策划
            </router-link>
            <router-link
              v-for="sub in subs[pr.id] ?? []"
              :key="sub.id"
              :to="`/s/${sub.id}/target`"
              :class="{ on: route.params.subId === sub.id }"
            >
              目标定义 · {{ sub.name }}
            </router-link>
          </div>
        </div>
        <div v-if="!projects.length" class="small muted" style="padding: 6px 12px">还没有项目，先去“新建项目”</div>
      </div>
    </div>
  </aside>
</template>