<script setup lang="ts">
import { computed, ref } from 'vue'
import type { PageContext } from '@/composables/usePageView'
import { useToast } from '@/composables/useToast'
import { ApiError } from '@/api/client'

const props = defineProps<{ ctx: PageContext; scopeLabel: string }>()
const toast = useToast()

const data = computed(() => props.ctx.data.value)
const rev = computed(() => data.value?.revision ?? null)
const statusClass = computed(() => (rev.value?.status === 'draft' ? 'warn' : 'ok'))
const showPublish = ref(false)
const reason = ref('')
const needReason = computed(() => (rev.value?.rev_no ?? 1) > 1)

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
    toast.push('已开新草稿，旧版本已冻结')
  } catch (e) {
    toast.push(e instanceof ApiError ? e.message : '开草稿失败', 'err')
  }
}
</script>

<template>
  <div v-if="rev" class="card">
    <div class="hstack wrap" style="gap: 12px">
      <span class="badge">{{ scopeLabel }}</span>
      <strong>V{{ rev.rev_no }}</strong>
      <span class="badge" :class="statusClass">{{ rev.status === 'draft' ? '草稿' : '已发布' }}</span>
      <span v-if="rev.published_at" class="small muted">发布于 {{ rev.published_at.slice(0, 10) }}</span>

      <span v-if="data?.ref_pin" class="small muted">
        引用开发策划：V{{ data.ref_pin.rev_no ?? '—' }}
        <span class="tag" :class="{ local: data.ref_pin.pinned }">{{ data.ref_pin.pinned ? '已钉住' : '默认最新已发布' }}</span>
      </span>

      <div class="spacer" style="flex: 1" />
      <span v-if="props.ctx.pendingCount.value" class="badge gray">待保存 {{ props.ctx.pendingCount.value }} 格</span>
      <span v-if="props.ctx.saving.value" class="badge gray">保存中…</span>
      <button class="btn sm" :disabled="!props.ctx.pendingCount.value" @click="props.ctx.flush()">立即保存</button>
      <button v-if="rev.status === 'draft'" class="btn sm primary" @click="showPublish = true">发布版本</button>
      <button v-else class="btn sm" @click="doDraft">开新草稿</button>
    </div>
    <div v-if="props.ctx.error.value" class="small" style="color: var(--bad); margin-top: 8px">{{ props.ctx.error.value }}</div>
  </div>

  <div v-if="showPublish" class="mask" @click.self="showPublish = false">
    <div class="modal" style="max-width: 460px">
      <div class="modal-head">发布 V{{ rev?.rev_no }}</div>
      <div class="modal-body">
        <p class="small muted" style="margin-top: 0">
          发布后该版本冻结、不可修改；目标定义对它的引用同时固定。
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