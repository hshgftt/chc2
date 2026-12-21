<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { PLATFORM_PAGES, useNavStore } from '@/stores/nav'

const route = useRoute()
const nav = useNavStore()
const openPlatform = ref<string | null>(null)
const openProject = ref<string | null>(null)
const openTop = ref<Record<string, boolean>>({ dashboard: true, platform: true, project: true })

const toggleTop = (key: string) => (openTop.value[key] = !openTop.value[key])

async function toggleProject(id: string) {
  openProject.value = openProject.value === id ? null : id
  await nav.ensureSubs(id)
}

const isPlatformActive = (id: string) => route.params.platformId === id
const isProjectActive = (id: string) => route.params.projectId === id

onMounted(async () => {
  if (!nav.loaded) await nav.load()
  if (route.params.platformId) openPlatform.value = String(route.params.platformId)
  if (route.params.projectId) {
    openProject.value = String(route.params.projectId)
    await nav.ensureSubs(String(route.params.projectId))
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
        <div v-for="p in nav.platforms" :key="p.id" class="nav-branch">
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
        <div v-for="pr in nav.projects" :key="pr.id" class="nav-branch">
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
              v-for="sub in nav.subs[pr.id] ?? []"
              :key="sub.id"
              :to="`/s/${sub.id}/target`"
              :class="{ on: route.params.subId === sub.id }"
            >
              目标定义 · {{ sub.name }}
            </router-link>
          </div>
        </div>
        <div v-if="!nav.projects.length" class="small muted" style="padding: 6px 12px">还没有项目，先去“新建项目”</div>
      </div>
    </div>
  </aside>
</template>