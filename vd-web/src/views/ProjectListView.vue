<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import { useNavStore } from '@/stores/nav'
import { useMetaStore } from '@/stores/meta'

const router = useRouter()
const toast = useToast()
const nav = useNavStore()
const meta = useMetaStore()

const loading = ref(true)
const showCreate = ref(false)
const busy = ref(false)
const draft = ref({ code: '', name: '', platform_id: '', sub_names: 'E1,E2' })

const projects = computed(() => nav.projects)
const platforms = computed(() => meta.platforms)

async function load() {
  loading.value = true
  try {
    await Promise.all([nav.reloadProjects(), meta.loadPlatforms()])
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '加载失败', 'err')
  } finally {
    loading.value = false
  }
}

async function create() {
  if (!draft.value.code.trim() || !draft.value.name.trim()) {
    toast.push('代号和名称必填', 'err')
    return
  }
  busy.value = true
  try {
    const names = draft.value.sub_names.split(/[,，\s]+/).filter(Boolean)
    const res = await api.post<{ project_id: string }>('/projects', {
      code: draft.value.code.trim(),
      name: draft.value.name.trim(),
      platform_id: draft.value.platform_id || null,
      sub_project_names: names.length ? names : undefined,
    })
    showCreate.value = false
    toast.push('项目已创建，V1 草稿可编辑')
    await nav.reloadProjects()
    await router.push(`/p/${res.project_id}/planning`)
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '创建失败', 'err')
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <h1>项目</h1>
      <span class="sub">先开发策划，再定目标</span>
      <div class="spacer" style="flex: 1" />
      <button class="btn primary" @click="showCreate = true">+ 新建项目</button>
    </div>

    <div class="card flush">
      <div v-if="loading" class="empty-state">加载中…</div>
      <div v-else-if="!projects.length" class="empty-state">还没有项目，先建一个。</div>
      <table v-else class="grid">
        <thead>
          <tr>
            <th>代号</th>
            <th>名称</th>
            <th>平台</th>
            <th>草稿</th>
            <th>已发布</th>
            <th style="width: 140px"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in projects" :key="p.id">
            <td class="mono">{{ p.code }}</td>
            <td><strong>{{ p.name }}</strong></td>
            <td class="small muted">{{ platforms.find((x) => x.id === p.platform_id)?.name ?? '—' }}</td>
            <td>
              <span v-if="p.draft_rev_no" class="badge warn">V{{ p.draft_rev_no }}</span>
              <span v-else class="muted small">—</span>
            </td>
            <td>
              <span v-if="p.published_rev_no" class="badge ok">V{{ p.published_rev_no }}</span>
              <span v-else class="muted small">未发布</span>
            </td>
            <td>
              <router-link :to="`/p/${p.id}/planning`"><button class="btn sm">开发策划</button></router-link>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="showCreate" class="mask" @click.self="showCreate = false">
      <div class="modal">
        <div class="modal-head">新建项目</div>
        <div class="modal-body">
          <div class="form-grid">
            <div class="field">
              <label>项目代号</label>
              <input v-model="draft.code" class="input" placeholder="VD-PJ-002" />
            </div>
            <div class="field">
              <label>项目名称</label>
              <input v-model="draft.name" class="input" placeholder="R0 平台首款车型" />
            </div>
            <div class="field">
              <label>平台</label>
              <select v-model="draft.platform_id" class="select">
                <option value="">暂不指定</option>
                <option v-for="p in platforms" :key="p.id" :value="p.id">{{ p.name }}（{{ p.code }}）</option>
              </select>
            </div>
            <div class="field">
              <label>子项目（逗号分隔）</label>
              <input v-model="draft.sub_names" class="input" placeholder="E1,E2" />
            </div>
          </div>
          <p class="small muted" style="margin-bottom: 0">
            会同时建好 V1 草稿、项目级内容、每个子项目的工作阶段矩阵（20 项）与 10 个节点。
          </p>
        </div>
        <div class="modal-foot">
          <button class="btn" @click="showCreate = false">取消</button>
          <button class="btn primary" :disabled="busy" @click="create">{{ busy ? '创建中…' : '创建' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>