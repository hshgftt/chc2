<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ApiError } from '@/api/client'
import type { Checklist, SubProject, TuningPlan, VehicleParam } from '@/api/types'
import { usePlanningStore } from '@/stores/planning'
import { useMetaStore } from '@/stores/meta'
import { useAuthStore } from '@/stores/auth'
import { useApprovalStore } from '@/stores/approval'
import { useToast } from '@/composables/useToast'
import ApprovalBar from '@/components/ApprovalBar.vue'

const props = defineProps<{ projectId: string }>()
const planning = usePlanningStore()
const meta = useMetaStore()
const auth = useAuthStore()
const approvalStore = useApprovalStore()
const toast = useToast()

const {
  view, loading, activeSub, editable, canAssumeSame, revisions,
  profile, directions, params, subForm, sameSource, newSubName, schemes,
  perm, canSubmit, canApprove, isAdmin, actorId,
} = storeToRefs(planning)

const pendingApproval = computed(() => approvalStore.pendingByScope[`project:${props.projectId}`] ?? null)

const catalog = computed(() => meta.catalog)
const brands = computed(() => meta.brands)

/* 表单字段骨架（展示配置放组件里；数据与动作都在 Pinia 的 planning store） */
const PARAM_GROUPS: Array<{ title: string; items: Array<{ key: keyof VehicleParam; label: string; unit?: string; kind: 'num' | 'text' }> }> = [
  {
    title: '尺寸与载荷',
    items: [
      { key: 'wheelbase_mm', label: '轴距', unit: 'mm', kind: 'num' },
      { key: 'track_width_text', label: '轮距（可带公差）', unit: 'mm', kind: 'text' },
      { key: 'front_axle_load_half_kg', label: '前轴荷（半载）', unit: 'kg', kind: 'num' },
      { key: 'rear_axle_load_half_kg', label: '后轴荷（半载）', unit: 'kg', kind: 'num' },
      { key: 'design_mass_half_kg', label: '设计质量（半载）', unit: 'kg', kind: 'num' },
      { key: 'front_axle_ratio_pct', label: '前轴荷比', unit: '%', kind: 'num' },
      { key: 'cg_height_mm', label: '质心高', unit: 'mm', kind: 'num' },
      { key: 'cg_y_mm', label: '质心 Y', unit: 'mm', kind: 'num' },
      { key: 'inertia_iyy', label: 'Iyy', unit: 'kg·m²', kind: 'num' },
      { key: 'inertia_izz', label: 'Izz', unit: 'kg·m²', kind: 'num' },
      { key: 'ydi', label: 'YDI', kind: 'num' },
      { key: 'pdi', label: 'PDI', kind: 'num' },
    ],
  },
  {
    title: '转向',
    items: [
      { key: 'steering_supplier', label: '转向供应商', kind: 'text' },
      { key: 'steering_type', label: '转向型式', kind: 'text' },
      { key: 'rear_steer_supplier', label: '后轮转向供应商', kind: 'text' },
      { key: 'rear_steer_type', label: '后轮转向型式', kind: 'text' },
      { key: 'rear_steer_max_angle', label: '后轮最大转角', unit: 'deg', kind: 'num' },
    ],
  },
  {
    title: '动力总成',
    items: [
      { key: 'energy_type', label: '能源类型', kind: 'text' },
      { key: 'drive_type', label: '驱动型式', kind: 'text' },
      { key: 'accel_0_100_s', label: '0-100 加速', unit: 's', kind: 'num' },
      { key: 'ev_range_km', label: '纯电续航', unit: 'km', kind: 'num' },
    ],
  },
  {
    title: '悬置',
    items: [
      { key: 'mount_layout_front', label: '前悬置布置', kind: 'text' },
      { key: 'mount_type_front', label: '前悬置型式', kind: 'text' },
      { key: 'hydraulic_mount_pos_front', label: '前液压悬置位置', kind: 'text' },
      { key: 'mount_layout_rear', label: '后悬置布置', kind: 'text' },
      { key: 'mount_type_rear', label: '后悬置型式', kind: 'text' },
      { key: 'hydraulic_mount_pos_rear', label: '后液压悬置位置', kind: 'text' },
    ],
  },
]

const DETAIL_FIELDS: Record<string, Array<{ key: string; label: string }>> = {
  damper: [
    { key: 'damper_type', label: '减振器型式' },
    { key: 'valve_type', label: '阀系' },
    { key: 'valve_version', label: '阀系版本' },
    { key: 'supplier', label: '供应商' },
  ],
  spring_stabilizer: [
    { key: 'spring_type', label: '弹簧型式' },
    { key: 'spring_supplier', label: '弹簧供应商' },
    { key: 'stabilizer_type', label: '稳定杆型式' },
    { key: 'stabilizer_supplier', label: '稳定杆供应商' },
  ],
  tire: [
    { key: 'front_tire_spec', label: '前胎规格' },
    { key: 'front_supplier', label: '前胎供应商' },
    { key: 'rear_tire_spec', label: '后胎规格' },
    { key: 'rear_supplier', label: '后胎供应商' },
  ],
  steering: [
    { key: 'model', label: '转向型号' },
    { key: 'hardware_supplier', label: '硬件供应商' },
    { key: 'software_supplier', label: '软件供应商' },
  ],
}

const tuningDomains = computed(() => catalog.value?.tuning_domains ?? [])
const resultKinds = computed(() => catalog.value?.tuning_result_kinds ?? [])

function planOf(domain: string): TuningPlan | undefined {
  return activeSub.value?.tuning_plans.find((p) => p.domain === domain)
}

function checklistOf(sub: SubProject, kind: 'work_stage' | 'process_control', stageCode?: string): Checklist | undefined {
  return sub.checklists.find((c) => c.kind === kind && (stageCode === undefined || c.stage_code === stageCode))
}

function itemState(sub: SubProject, kind: 'work_stage' | 'process_control', stageCode: string | undefined, code: string) {
  return checklistOf(sub, kind, stageCode)?.items.find((i) => i.item_code === code) ?? null
}

function milestoneOf(sub: SubProject, node: string) {
  return sub.milestones.find((m) => m.node_code === node) ?? null
}

/* ---------------------------------------------------------------- 事件 → store 动作 */
function saveParams() {
  const body: Record<string, unknown> = {}
  for (const group of PARAM_GROUPS) {
    for (const item of group.items) {
      const v = params.value[item.key as string]
      body[item.key as string] = v === '' ? null : v
    }
  }
  void planning.saveParams(body)
}

function onParamInput(key: string, e: Event, kind: 'num' | 'text') {
  planning.onParamInput(key, (e.target as HTMLInputElement).value, kind)
}

async function patchPlan(plan: TuningPlan, patch: Record<string, unknown>) {
  await planning.patchPlan(plan, patch)
}

async function patchDetail(plan: TuningPlan, key: string, e: Event) {
  await planning.patchDetail(plan, key, (e.target as HTMLInputElement).value)
}

async function setState(
  sub: SubProject, kind: 'work_stage' | 'process_control', stageCode: string | undefined, code: string, e: Event,
) {
  await planning.setState(sub, kind, stageCode, code, (e.target as HTMLSelectElement).value || null)
}

async function onMilestoneState(sub: SubProject, node: string, e: Event) {
  await planning.onMilestoneState(sub, node, (e.target as HTMLSelectElement).value || null)
}

async function onMilestoneDate(sub: SubProject, node: string, e: Event) {
  await planning.onMilestoneDate(sub, node, (e.target as HTMLInputElement).value || null)
}

function onPickVersion(id: string | null) {
  void planning.onPickVersion(id ?? 'current')
}

function fail(e: unknown, fallback: string) {
  toast.push(e instanceof ApiError ? e.message : fallback, 'err')
}

async function onSubmit(payload: { reason: string | null; comment: string | null }) {
  await planning.submit(payload)
}

async function onCancelSubmit() {
  await planning.cancelSubmit()
}

async function onApprove(payload: { approvalId: string; comment: string | null }) {
  try {
    const res = await approvalStore.approve(payload.approvalId, payload.comment)
    await planning.refreshAfterAction()
    const next = res.next_draft ? `，已自动开 V${res.next_draft.rev_no} 草稿` : ''
    toast.push(`已通过并发布 V${res.revision.rev_no}${next}`)
  } catch (e) {
    fail(e, '审批失败')
  }
}

async function onReject(payload: { approvalId: string; comment: string }) {
  try {
    await approvalStore.reject(payload.approvalId, payload.comment)
    await planning.refreshAfterAction()
    toast.push('已驳回，版本退回草稿')
  } catch (e) {
    fail(e, '驳回失败')
  }
}

async function onPublish(reason: string | null) {
  await planning.publish(reason)
}

async function onRestore(fromRevisionId: string) {
  await planning.restore(fromRevisionId)
}

const {
  saveProfile, toggleDirection, saveSub, addSub, ensurePlans, assumeSameAll,
  switchSub,
} = planning

onMounted(async () => {
  await planning.boot(props.projectId)
})

// 切用户：权限、待审批单可能都变了，重新拉一遍（不动当前正在看的版本）
watch(
  () => auth.userId,
  async () => {
    await planning.loadPermissions(true)
    await planning.syncApproval()
  },
)
</script>

<template>
  <div class="page">
    <div class="page-head">
      <h1>{{ view?.project.name ?? '开发策划' }}</h1>
      <span v-if="view" class="tag mono">{{ view.project.code }}</span>
      <div class="spacer" style="flex: 1" />
    </div>

    <ApprovalBar
      v-if="view"
      :rev="view.revision"
      :revisions="revisions"
      scope-label="开发策划"
      :can-edit="editable"
      :has-edit-perm="Boolean(perm?.can_edit)"
      :can-submit="canSubmit"
      :can-approve="canApprove"
      :is-admin="isAdmin"
      :actor-id="actorId"
      :pending-approval="pendingApproval"
      @pick-version="onPickVersion"
      @submit="onSubmit"
      @cancel-submit="onCancelSubmit"
      @approve="onApprove"
      @reject="onReject"
      @publish="onPublish"
      @restore="onRestore"
    />

    <div v-if="view && !editable && !pendingApproval" class="card history-note" style="margin-top: -4px">
      <strong>当前只读。</strong>
      {{ view.revision.status === 'published' ? '这是已发布的历史快照，不支持保存；要改请回到当前版草稿。' : '当前账号在该项目没有编辑权限（可在页头切换用户，或联系项目管理员授权）。' }}
    </div>

    <div v-if="loading" class="card empty-state">加载中…</div>

    <template v-else-if="view && catalog">
      <!-- 只读 / 审批中：整块 fieldset 一次性禁用全部控件，保存/提交在页头就被拦住，后端也会 403/409 兜底 -->
      <fieldset class="plain-fieldset" :disabled="!editable">
      <!-- 项目信息 -->
      <div class="card">
        <div class="hstack" style="margin-bottom: 12px">
          <h2>项目信息</h2>
          <span class="small muted">整页一条版本轨：这里保存即进入当前草稿</span>
          <div class="spacer" style="flex: 1" />
          <button class="btn sm primary" :disabled="!editable" @click="saveProfile">保存</button>
        </div>
        <div class="form-grid">
          <div class="field">
            <label>品牌</label>
            <select v-model="profile.brand_code" class="select" :disabled="!editable">
              <option :value="null">—</option>
              <option v-for="b in brands" :key="b.code" :value="b.code">{{ b.name }}</option>
            </select>
          </div>
          <div class="field">
            <label>大系列</label>
            <input v-model="profile.series" class="input" :disabled="!editable" />
          </div>
          <div class="field">
            <label>销售区域</label>
            <input v-model="profile.sales_region" class="input" :disabled="!editable" />
          </div>
          <div class="field">
            <label>是否出口</label>
            <select v-model="profile.is_export" class="select" :disabled="!editable">
              <option :value="null">—</option>
              <option :value="true">是</option>
              <option :value="false">否</option>
            </select>
          </div>
          <div class="field">
            <label>产品总监</label>
            <input v-model="profile.product_director" class="input" :disabled="!editable" />
          </div>
          <div class="field">
            <label>研发经理</label>
            <input v-model="profile.rd_manager" class="input" :disabled="!editable" />
          </div>
          <div class="field">
            <label>项目经理</label>
            <input v-model="profile.project_manager" class="input" :disabled="!editable" />
          </div>
          <div class="field">
            <label>性能经理</label>
            <input v-model="profile.perf_manager" class="input" :disabled="!editable" />
          </div>
          <div class="field">
            <label>动力学驾驶风格定位</label>
            <input v-model="profile.driving_style" class="input" placeholder="舒适 / 运动" :disabled="!editable" />
          </div>
          <div class="field">
            <label>市场定位</label>
            <select v-model="profile.market_position" class="select" :disabled="!editable">
              <option :value="null">—</option>
              <option v-for="m in catalog.market_positions" :key="m" :value="m">{{ m }}</option>
            </select>
          </div>
          <div class="field wide">
            <label>性能提升方向（多选）</label>
            <div class="hstack wrap">
              <label v-for="d in catalog.perf_improve_directions" :key="d.code" class="hstack small" style="gap: 4px">
                <input
                  type="checkbox"
                  :checked="directions.includes(d.code)"
                  :disabled="!editable"
                  @change="toggleDirection(d.code)"
                />
                {{ d.label }}
              </label>
            </div>
          </div>
          <div class="field wide">
            <label>项目变化点</label>
            <textarea v-model="profile.change_points" class="textarea" :disabled="!editable" />
          </div>
          <div class="field wide">
            <label>项目开发背景</label>
            <textarea v-model="profile.background" class="textarea" :disabled="!editable" />
          </div>
        </div>
      </div>

      <!-- 子项目切换 -->
      <div class="card">
        <div class="hstack wrap" style="gap: 8px">
          <h2>子项目</h2>
          <button
            v-for="s in view.sub_projects"
            :key="s.id"
            class="btn sm"
            :class="{ primary: s.id === activeSub?.id }"
            @click="switchSub(s.id)"
          >
            {{ s.name }}
          </button>
          <span class="muted small">每个子项目独立一条目标定义版本轨</span>
          <div class="spacer" style="flex: 1" />
          <router-link v-if="activeSub" :to="`/s/${activeSub.id}/target`"><button class="btn sm">目标定义 →</button></router-link>
          <router-link v-if="activeSub" :to="`/s/${activeSub.id}/modules`"><button class="btn sm">平台模块 →</button></router-link>
        </div>
      </div>

      <template v-if="activeSub">
        <!-- 子项目基础信息 -->
        <div class="card">
          <div class="hstack" style="margin-bottom: 12px">
            <h2>{{ activeSub.name }} · 基础信息</h2>
            <div class="spacer" style="flex: 1" />
            <button class="btn sm primary" :disabled="!editable" @click="saveSub">保存</button>
          </div>
          <div class="form-grid">
            <div class="field">
              <label>子项目名称</label>
              <input v-model="subForm.name" class="input" :disabled="!editable" />
            </div>
            <div class="field">
              <label>前悬架方案</label>
              <select v-model="subForm.front_scheme_id" class="select" :disabled="!editable">
                <option :value="''">—</option>
                <option v-for="s in schemes" :key="s.id" :value="s.id">{{ s.scheme_name }}</option>
              </select>
            </div>
            <div class="field">
              <label>后悬架方案</label>
              <select v-model="subForm.rear_scheme_id" class="select" :disabled="!editable">
                <option :value="''">—</option>
                <option v-for="s in schemes" :key="s.id" :value="s.id">{{ s.scheme_name }}</option>
              </select>
            </div>
          </div>
        </div>

        <!-- 整车参数 -->
        <div class="card">
          <div class="hstack" style="margin-bottom: 12px">
            <h2>整车参数及配置</h2>
            <span class="small muted">目标定义页的「本项目输入」和 BDS 都由这里派生</span>
            <div class="spacer" style="flex: 1" />
            <button class="btn sm primary" :disabled="!editable" @click="saveParams">保存</button>
          </div>
          <div v-for="group in PARAM_GROUPS" :key="group.title" style="margin-bottom: 14px">
            <h3 style="margin-bottom: 8px; color: var(--ink-2)">{{ group.title }}</h3>
            <div class="form-grid">
              <div v-for="item in group.items" :key="item.key as string" class="field">
                <label>{{ item.label }}<span v-if="item.unit" class="muted">（{{ item.unit }}）</span></label>
                <input
                  class="input"
                  :value="params[item.key as string] ?? ''"
                  :disabled="!editable"
                  @input="onParamInput(item.key as string, $event, item.kind)"
                />
              </div>
            </div>
          </div>
        </div>

        <!-- 调校策划 -->
        <div class="card flush">
          <div class="card-head">
            <h2>调校策划</h2>
            <span class="small muted">共享列在主表，领域列在 1:1 子表</span>
            <div class="spacer" style="flex: 1" />
            <button class="btn sm" :disabled="!editable" @click="ensurePlans">生成四个领域</button>
          </div>
          <div class="table-wrap">
            <table class="grid">
              <thead>
                <tr>
                  <th style="min-width: 130px">领域</th>
                  <th style="min-width: 110px">策划结果</th>
                  <th style="min-width: 130px">借用/视同来源</th>
                  <th>领域参数</th>
                  <th style="min-width: 160px">策划逻辑</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="d in tuningDomains" :key="d.code">
                  <td class="row-head">{{ d.label }}</td>
                  <td>
                    <select
                      v-if="planOf(d.code)"
                      class="select"
                      style="height: 28px"
                      :value="planOf(d.code)!.result_kind ?? ''"
                      :disabled="!editable"
                      @change="patchPlan(planOf(d.code)!, { result_kind: ($event.target as HTMLSelectElement).value || null })"
                    >
                      <option value="">—</option>
                      <option v-for="k in resultKinds" :key="k.code" :value="k.code">{{ k.label }}</option>
                    </select>
                    <span v-else class="muted small">未生成</span>
                  </td>
                  <td>
                    <select
                      v-if="planOf(d.code)"
                      class="select"
                      style="height: 28px"
                      :value="planOf(d.code)!.result_ref_sub_project_id ?? ''"
                      :disabled="!editable"
                      @change="patchPlan(planOf(d.code)!, { result_ref_sub_project_id: ($event.target as HTMLSelectElement).value || null })"
                    >
                      <option value="">—</option>
                      <option v-for="s in view.sub_projects" :key="s.id" :value="s.id">{{ s.name }}</option>
                    </select>
                  </td>
                  <td>
                    <div v-if="planOf(d.code)" class="hstack wrap" style="gap: 6px">
                      <input
                        v-for="f in DETAIL_FIELDS[d.code] ?? []"
                        :key="f.key"
                        class="input"
                        style="height: 28px; width: 120px"
                        :placeholder="f.label"
                        :value="planOf(d.code)!.detail?.[f.key] ?? ''"
                        :disabled="!editable"
                        @change="patchDetail(planOf(d.code)!, f.key, $event)"
                      />
                    </div>
                  </td>
                  <td>
                    <input
                      v-if="planOf(d.code)"
                      class="input"
                      style="height: 28px"
                      :value="planOf(d.code)!.logic_note ?? ''"
                      :disabled="!editable"
                      @change="patchPlan(planOf(d.code)!, { logic_note: ($event.target as HTMLInputElement).value || null })"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 工作阶段策划矩阵 -->
        <div class="card flush">
          <div class="card-head">
            <h2>工作阶段策划</h2>
            <span class="small muted">阶段 × 事项矩阵；22 列宽表已拆成 20 行数据</span>
            <div class="spacer" style="flex: 1" />
            <template v-if="canAssumeSame">
              <select v-model="sameSource" class="select" style="height: 28px; width: 120px">
                <option v-for="s in view.sub_projects.filter((x) => x.id !== activeSub?.id)" :key="s.id" :value="s.id">
                  视同 {{ s.name }}
                </option>
              </select>
              <button class="btn sm" :disabled="!editable" @click="assumeSameAll">整表视同</button>
            </template>
          </div>
          <div class="table-wrap">
            <table class="grid matrix">
              <thead>
                <tr>
                  <th class="sticky-col" style="min-width: 200px">工作阶段事项</th>
                  <th v-for="s in view.sub_projects" :key="s.id" style="min-width: 120px; text-align: center">{{ s.name }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in catalog.work_stage_items" :key="item.code">
                  <td class="sticky-col">{{ item.label }}</td>
                  <td v-for="s in view.sub_projects" :key="s.id" style="text-align: center">
                    <select
                      class="select"
                      style="height: 26px"
                      :value="itemState(s, 'work_stage', undefined, item.code)?.state ?? ''"
                      :disabled="!editable"
                      @change="setState(s, 'work_stage', undefined, item.code, $event)"
                    >
                      <option value="">—</option>
                      <option value="yes">是</option>
                      <option value="no">否</option>
                      <option value="same">视同</option>
                      <option value="na">不涉及</option>
                    </select>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 进程管控 -->
        <div class="card flush">
          <div class="card-head">
            <h2>进程管控</h2>
            <span class="small muted">6 个阶段 × 文档项，同一套矩阵模型</span>
          </div>
          <div class="table-wrap">
            <table class="grid matrix">
              <thead>
                <tr>
                  <th class="sticky-col" style="min-width: 240px">阶段 / 交付物</th>
                  <th v-for="s in view.sub_projects" :key="s.id" style="min-width: 110px; text-align: center">{{ s.name }}</th>
                </tr>
              </thead>
              <tbody>
                <template v-for="stage in catalog.process_control_stages" :key="stage.code">
                  <tr>
                    <td :colspan="view.sub_projects.length + 1" style="background: #fafbfd; font-weight: 600; color: #3d4553">
                      {{ stage.label }}
                    </td>
                  </tr>
                  <tr v-for="doc in stage.items" :key="`${stage.code}-${doc.code}`">
                    <td class="sticky-col" style="padding-left: 22px">{{ doc.label }}</td>
                    <td v-for="s in view.sub_projects" :key="s.id" style="text-align: center">
                      <select
                        class="select"
                        style="height: 26px"
                        :value="itemState(s, 'process_control', stage.code, doc.code)?.state ?? ''"
                        :disabled="!editable"
                        @change="setState(s, 'process_control', stage.code, doc.code, $event)"
                      >
                        <option value="">—</option>
                        <option value="yes">已交付</option>
                        <option value="no">未交付</option>
                        <option value="same">视同</option>
                        <option value="na">不涉及</option>
                      </select>
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 节点 -->
        <div class="card flush">
          <div class="card-head">
            <h2>项目节点</h2>
            <span class="small muted">三态：日期 / 视同 / 不涉及</span>
          </div>
          <div class="table-wrap">
            <table class="grid matrix">
              <thead>
                <tr>
                  <th class="sticky-col" style="min-width: 160px">节点</th>
                  <th v-for="s in view.sub_projects" :key="s.id" style="min-width: 210px">{{ s.name }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="node in catalog.milestone_nodes" :key="node.code">
                  <td class="sticky-col">{{ node.label }}</td>
                  <td v-for="s in view.sub_projects" :key="s.id">
                    <div class="hstack" style="gap: 4px">
                      <select
                        class="select"
                        style="height: 26px; width: 84px"
                        :value="milestoneOf(s, node.code)?.state ?? ''"
                        :disabled="!editable"
                        @change="onMilestoneState(s, node.code, $event)"
                      >
                        <option value="">—</option>
                        <option value="date">日期</option>
                        <option value="same">视同</option>
                        <option value="na">不涉及</option>
                      </select>
                      <input
                        v-if="milestoneOf(s, node.code)?.state === 'date'"
                        type="date"
                        class="input"
                        style="height: 26px; width: 132px"
                        :value="milestoneOf(s, node.code)?.date_value ?? ''"
                        :disabled="!editable"
                        @change="onMilestoneDate(s, node.code, $event)"
                      />
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>

      <!-- 加子项目 -->
      <div class="card">
        <div class="hstack wrap">
          <h2>添加子项目</h2>
          <input v-model="newSubName" class="input" style="width: 140px; height: 28px" placeholder="E3" :disabled="!editable" />
          <button class="btn sm" :disabled="!editable" @click="addSub">添加</button>
          <span class="small muted">会自动铺 20 项阶段矩阵 + 6 张进程管控 + 10 个节点</span>
        </div>
      </div>
      </fieldset>
    </template>

    <div v-else class="card empty-state">项目还没有版本数据。</div>
  </div>
</template>