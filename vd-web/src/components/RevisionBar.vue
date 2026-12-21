<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { PageContext } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'
import { ApiError } from '@/api/client'
import type { Revision } from '@/api/types'
import { useMetaStore } from '@/stores/meta'

const props = defineProps<{
  ctx: PageContext
  scopeLabel: string
  /** 目标定义页传项目 id：页头要能选「引用哪个开发策划版本」 */
  projectId?: string | null
}>()
const toast = useToast()
const meta = useMetaStore()

const data = computed(() => props.ctx.data.value)
const rev = computed(() => data.value?.revision ?? null)
const statusClass = computed(() => (rev.value?.status === 'draft' ? 'warn' : 'ok'))
const isHistory = computed(() => Boolean(rev.value && rev.value.status !== 'draft'))

const showPublish = ref(false)
const reason = ref('')
const needReason = computed(() => (rev.value?.rev_no ?? 1) > 1)

/* 版本下拉：草稿 + 全部历史版，选中即只读查看 */
const versions = computed(() => props.ctx.revisions.value)
/** 没有草稿 = 全部归档（例如别的同事刚升完版）：此时需要一个「开启新版本」的入口 */
const hasDraft = computed(() => versions.value.some((v) => v.status === 'draft'))
const draftLabel = computed(() => (hasDraft.value ? '最新（草稿）' : '最新（已发布）'))

async function onPickVersion(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  try {
    await props.ctx.switchRevision(value === 'current' ? null : value)
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '切换版本失败', 'err')
  }
}

/* 引用开发策划：跟随最新（活表）或钉住某个已发布版；版本列表来自 meta store 缓存 */
const refBusy = ref(false)
const refOptions = computed<Revision[]>(() => (props.projectId ? meta.projectRevisions[props.projectId] ?? [] : []))
const latestPublished = computed<Revision | null>(() => {
  const list = refOptions.value.filter((r) => r.status === 'published')
  return list.length ? list.reduce((a, b) => (b.rev_no > a.rev_no ? b : a)) : null
})

async function loadRefOptions() {
  if (!props.projectId) return
  try {
    await meta.loadProjectRevisions(props.projectId)
  } catch {
    /* 拿不到引用版本列表时不挡页面，下拉只显示「跟随最新」 */
  }
}

/** 引用状态提示：跟随最新但上游已更新（stale），或钉住的版本落后于最新已发布 */
const pinInfo = computed(() => data.value?.ref_pin ?? null)
const upstreamHint = computed<{ kind: 'stale' | 'newer'; latest: Revision } | null>(() => {
  const p = pinInfo.value
  const latest = latestPublished.value
  if (!p || !latest) return null
  if (!p.pinned && p.stale) return { kind: 'stale', latest }
  if (p.pinned && latest.rev_no > (p.rev_no ?? 0)) return { kind: 'newer', latest }
  return null
})

async function onPickRef(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  refBusy.value = true
  try {
    await props.ctx.pin(value === 'latest' ? null : value)
    if (props.projectId) await meta.loadProjectRevisions(props.projectId, true)
    toast.push(value === 'latest' ? '已改回跟随最新已发布' : '已钉住该引用版本')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '设置引用失败', 'err')
  } finally {
    refBusy.value = false
  }
}

/** 一键改为引用上游最新已发布版（消除 stale / 落后提示，钉到该版） */
async function adoptLatest() {
  const hint = upstreamHint.value
  if (!hint || !props.projectId) return
  refBusy.value = true
  try {
    await props.ctx.pin(hint.latest.id)
    await meta.loadProjectRevisions(props.projectId, true)
    toast.push(`已改为引用开发策划 V${hint.latest.rev_no}`)
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '设置引用失败', 'err')
  } finally {
    refBusy.value = false
  }
}

async function doPublish() {
  if (needReason.value && !reason.value.trim()) {
    toast.push('第 2 版起发布必须填写升版原因', 'err')
    return
  }
  try {
    await props.ctx.publish(reason.value.trim() || undefined)
    showPublish.value = false
    reason.value = ''
    toast.push('已发布，该版本冻结')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '发布失败', 'err')
  }
}

async function doDraft() {
  try {
    await props.ctx.openDraft()
    toast.push('已开新草稿，内容从上一版克隆')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '开草稿失败', 'err')
  }
}

onMounted(loadRefOptions)
</script>

<template>
  <div v-if="rev" class="card">
    <div class="hstack wrap" style="gap: 10px">
      <span class="badge">{{ scopeLabel }}</span>

      <select class="select" style="width: 190px; height: 28px" :value="isHistory ? rev.id : 'current'" @change="onPickVersion">
        <option value="current">{{ draftLabel }}</option>
        <option v-for="v in versions" :key="v.id" :value="v.id">
          V{{ v.rev_no }} · {{ v.status === 'draft' ? '草稿' : '已发布' }}{{ v.published_at ? ' · ' + v.published_at.slice(5, 10) : '' }}
        </option>
      </select>

      <span class="badge" :class="isHistory ? 'ok' : statusClass">{{ isHistory ? '历史版 · 只读' : '草稿' }}</span>
      <span v-if="rev.published_at" class="small muted">发布于 {{ rev.published_at.slice(0, 10) }}</span>
      <button v-if="isHistory" class="btn sm" @click="props.ctx.switchRevision(null)">回到当前版</button>
      <button v-if="isHistory && !hasDraft" class="btn sm primary" @click="doDraft">开启新版本</button>

      <template v-if="projectId">
        <span class="small muted" style="margin-left: 6px">引用开发策划</span>
        <select
          class="select"
          style="width: 210px; height: 28px"
          :disabled="refBusy || isHistory"
          :value="pinInfo?.pinned ? pinInfo.revision_id ?? 'latest' : 'latest'"
          @change="onPickRef"
        >
          <option value="latest">跟随最新已发布（活表）</option>
          <option v-for="v in refOptions.filter((r) => r.status === 'published')" :key="v.id" :value="v.id">
            V{{ v.rev_no }}{{ v.reason ? ' · ' + v.reason.slice(0, 12) : '' }}
          </option>
        </select>
        <span class="tag" :class="{ local: pinInfo?.pinned }">
          {{ pinInfo?.pinned ? `已钉住 V${pinInfo.rev_no ?? '—'}` : `当前 V${pinInfo?.rev_no ?? '—'}` }}
        </span>
        <template v-if="upstreamHint">
          <span
            class="badge warn"
            :title="
              upstreamHint.kind === 'stale'
                ? '开发策划已发布更新版本，本页「本项目输入」按最新版计算'
                : '开发策划有比当前钉住版本更新的已发布版本'
            "
          >
            {{ upstreamHint.kind === 'stale' ? '开发策划已更新' : '有新版本' }} V{{ upstreamHint.latest.rev_no }}
          </span>
          <button class="btn sm" :disabled="refBusy || isHistory" @click="adoptLatest">
            采用 V{{ upstreamHint.latest.rev_no }}
          </button>
        </template>
      </template>

      <div class="spacer" style="flex: 1" />
      <span v-if="props.ctx.pendingCount.value" class="badge gray">待保存 {{ props.ctx.pendingCount.value }} 格</span>
      <span v-if="props.ctx.saving.value" class="badge gray">保存中…</span>
      <button class="btn sm" :disabled="isHistory || !props.ctx.pendingCount.value" @click="props.ctx.flush()">立即保存</button>
      <button v-if="!isHistory" class="btn sm primary" @click="showPublish = true">升版</button>
    </div>

    <!-- 历史版：能看不能改，升版原因从该版记录里取 -->
    <div v-if="isHistory" class="history-note">
      <strong>V{{ rev.rev_no }} 已归档，只读。</strong>
      历史版为发布时的快照，不支持保存；如需修改请{{ hasDraft ? '回到当前版编辑后升版' : '点「开启新版本」克隆出新草稿再改' }}。
      <div v-if="rev.reason" class="small muted" style="margin-top: 4px">本版升版原因：{{ rev.reason }}</div>
    </div>
    <div v-if="props.ctx.error.value" class="small" style="color: var(--bad); margin-top: 8px">{{ props.ctx.error.value }}</div>
  </div>

  <div v-if="showPublish" class="mask" @click.self="showPublish = false">
    <div class="modal" style="max-width: 460px">
      <div class="modal-head">升版：把 V{{ rev?.rev_no }} 发布为归档版本</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          发布后该版本冻结、不可修改；下一版草稿从它克隆。目标定义跟随最新的引用会在发布时冻结为当前项目最新已发布版。
        </p>
        <div class="field">
          <label>升版原因{{ needReason ? '（必填）' : '（首发可留空）' }}</label>
          <textarea v-model="reason" class="textarea" placeholder="例：基础车由汉改为海豹，客观目标按新平台重算" />
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn" @click="showPublish = false">取消</button>
        <button class="btn primary" @click="doPublish">确认发布</button>
      </div>
    </div>
  </div>
</template>