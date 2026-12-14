<script setup lang="ts">
import { computed } from 'vue'
import type { PageRow, Panel } from '@/api/types'
import type { PageContext } from '@/composables/usePageView'
import ValueCell from './ValueCell.vue'
import { VERDICT_LABEL } from '@/utils/format'

const props = defineProps<{ panel: Panel; ctx: PageContext }>()

const canEdit = computed(() => props.ctx.editable.value)
const columns = computed(() => props.panel.columns)

/** 纯标识模块（衬套本体这种）：没有可填字段，就把行属性当只读列展示，
 *  免得渲染出一张只有行名的空表。 */
const attrColumns = computed(() => {
  const keys = new Set<string>()
  for (const row of props.panel.rows) {
    for (const key of Object.keys(row.attrs)) keys.add(key)
  }
  return Array.from(keys)
})

const attrLabel = (key: string) => ATTR_LABELS[key] ?? key

/** 按 section_key 分组，跨悬架/分组的结构行自动断开，避免一屏糊在一起 */
const sections = computed(() => {
  const groups: Array<{ section: string; rows: PageRow[] }> = []
  for (const row of props.panel.rows) {
    const last = groups[groups.length - 1]
    if (last && last.section === row.section_key) last.rows.push(row)
    else groups.push({ section: row.section_key, rows: [row] })
  }
  return groups
})

const verdictClass = (v?: string | null) => {
  if (!v) return 'gray'
  if (v === 'COMPETITIVE' || v === 'L' || v === 'A') return 'ok'
  if (v === 'C') return 'warn'
  return 'bad'
}

/** role 是判定/排序用的机器值，展示时换成人话 */
const ROLE_LABEL: Record<string, string> = {
  platform: '本平台',
  project: '本项目',
  base: '基础车',
  base_other: '其他基础车',
  core: '核心竞品',
  market: '市场竞品',
  other: '其他竞品',
}

/** 结构属性大多是接口原样字段名，能翻的翻一下，翻不了就原样显示 */
const ATTR_LABELS: Record<string, string> = {
  code: '编号',
  name: '名称',
  supplier: '供应商',
  category: '分类',
  suspensionScheme: '悬架方案',
  mountType: '安装点型式',
  bushingCode: '衬套编号',
  directionNote: '方向说明',
  label: '类型',
  indexName: '指标',
  paramType: '参数类型',
  damperType: '减振器型式',
  damperNote: '备注',
  springType: '弹簧',
  metric: '指标',
  position: '位置',
  spec: '规格',
  hydraulic: '液压',
  bearing: '轴承',
  comfort: '舒适',
  designLimit: '设计限位',
  linearLength: '线性段长度',
  legendCount: '图例数',
  value: '目标值',
  unit: '单位',
  section: '分组',
  condition: '工况',
  loadType: '工况',
  structureName: '结构件',
  direction: '方向',
  part: '部件',
  scheme: '方案',
  trackWidth: '轮距',
}

function cellOf(row: PageRow, fieldKey: string, dimKey: string) {
  return props.ctx.cellOf(row.row_id, fieldKey, dimKey)
}

function isPending(row: PageRow, fieldKey: string, dimKey: string) {
  return props.ctx.isPending(row.row_id, fieldKey, dimKey)
}

function save(row: PageRow, fieldKey: string, dimKey: string, cell: unknown) {
  props.ctx.setCell(row.row_id, fieldKey, dimKey, cell as never)
}

/** 治理列（受控等级 / 指标类型 / 达成确认）是文本值，直接按 text 形式写 */
function saveText(row: PageRow, fieldKey: string, dimKey: string, value: string) {
  props.ctx.setCell(row.row_id, fieldKey, dimKey, {
    value_form: 'text',
    num_min: null,
    num_max: null,
    text_value: value || null,
  })
}

const textOf = (row: PageRow, fieldKey: string, dimKey: string) =>
  props.ctx.cellOf(row.row_id, fieldKey, dimKey)?.text_value ?? ''
</script>

<template>
  <div class="card flush panel-block">
    <div class="panel-head">
      <h3>{{ panel.label }}</h3>
      <span class="tag">{{ panel.rows.length }} 行</span>
      <span v-if="panel.row_columns?.length" class="badge gray">含受控等级 / 指标类型</span>
      <div class="spacer" />
      <span v-if="!canEdit" class="badge gray">只读版本</span>
    </div>

    <div class="table-wrap">
      <!-- 行=指标，列=维度（主观/客观目标） -->
      <table v-if="panel.layout === 'metric_by_dim'" class="grid">
        <thead>
          <tr>
            <th class="sticky-col" style="min-width: 190px">指标</th>
            <th v-for="col in columns" :key="col.dim_key" class="cell">
              {{ col.label }}
              <div
                v-if="col.role && ROLE_LABEL[col.role] && ROLE_LABEL[col.role] !== col.label"
                class="small"
                style="font-weight: 400; color: #99a2b0"
              >
                {{ ROLE_LABEL[col.role] }}
              </div>
            </th>
            <th v-for="rc in panel.row_columns" :key="rc.field_key" style="width: 116px">{{ rc.label }}</th>
            <th style="width: 108px">判定</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(group, gi) in sections" :key="gi">
            <tr v-if="group.section">
              <td :colspan="columns.length + panel.row_columns.length + 2" style="background: #fafbfd; color: #6b7686; font-size: 12.5px">
                {{ group.section }}
              </td>
            </tr>
            <tr v-for="row in group.rows" :key="row.row_id">
              <td class="sticky-col row-head">
                {{ row.name }}
                <span v-if="row.unit" class="small muted">（{{ row.unit }}）</span>
                <span v-if="row.direction === 'min'" class="tag">越小越好</span>
              </td>
              <td v-for="col in columns" :key="col.dim_key" class="cell">
                <ValueCell
                  :cell="cellOf(row, 'target', col.dim_key)"
                  :unit="row.unit"
                  :readonly="!canEdit || col.readonly"
                  :pending="isPending(row, 'target', col.dim_key)"
                  @save="(c) => save(row, 'target', col.dim_key, c)"
                />
              </td>
              <td v-for="rc in panel.row_columns" :key="rc.field_key" class="cell">
                <select
                  v-if="rc.options?.length"
                  :value="textOf(row, rc.field_key, rc.dim_key)"
                  :disabled="!canEdit || !panel.editable"
                  @change="saveText(row, rc.field_key, rc.dim_key, ($event.target as HTMLSelectElement).value)"
                >
                  <option value="">—</option>
                  <option v-for="o in rc.options" :key="o.value" :value="o.value">{{ o.label }}</option>
                </select>
                <input
                  v-else
                  class="mini-input"
                  :value="textOf(row, rc.field_key, rc.dim_key)"
                  :readonly="!canEdit || !panel.editable"
                  @change="saveText(row, rc.field_key, rc.dim_key, ($event.target as HTMLInputElement).value)"
                />
              </td>
              <td>
                <span v-if="row.verdict" class="badge" :class="verdictClass(row.verdict)">
                  {{ VERDICT_LABEL[row.verdict] ?? row.verdict }}
                </span>
                <span v-else class="muted small">—</span>
              </td>
            </tr>
          </template>
        </tbody>
      </table>

      <!-- 标识类模块（衬套本体）：没有可填字段，展示行属性 -->
      <table v-else-if="panel.fields.length === 0" class="grid">
        <thead>
          <tr>
            <th class="sticky-col" style="min-width: 180px">实例</th>
            <th v-for="k in attrColumns" :key="k">{{ attrLabel(k) }}</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(group, gi) in sections" :key="gi">
            <tr v-if="group.section">
              <td :colspan="attrColumns.length + 1" style="background: #fafbfd; color: #6b7686; font-size: 12.5px">
                {{ group.section }}
              </td>
            </tr>
            <tr v-for="row in group.rows" :key="row.row_id">
              <td class="sticky-col row-head">{{ row.name }}</td>
              <td v-for="k in attrColumns" :key="k" class="small">{{ row.attrs[k] ?? '—' }}</td>
            </tr>
          </template>
        </tbody>
      </table>

      <!-- 行=结构实例，列=字段×维度（衬套/硬点这类平台驱动表） -->
      <table v-else class="grid">
        <thead>
          <tr class="group-head">
            <th class="sticky-col" :rowspan="columns.length > 1 ? 2 : 1" style="min-width: 180px; text-align: left">实例</th>
            <th v-for="f in panel.fields" :key="f.field_key" :colspan="columns.length">
              {{ f.label }}
              <span v-if="f.unit" class="small" style="font-weight: 400; color: #99a2b0">（{{ f.unit }}）</span>
            </th>
            <th
              v-for="rc in panel.row_columns"
              :key="rc.field_key"
              :rowspan="columns.length > 1 ? 2 : 1"
              style="width: 116px"
            >
              {{ rc.label }}
            </th>
          </tr>
          <tr v-if="columns.length > 1">
            <template v-for="f in panel.fields" :key="f.field_key">
              <th v-for="col in columns" :key="col.dim_key" class="cell" style="text-align: center">
                {{ col.label }}
              </th>
            </template>
          </tr>
        </thead>
        <tbody>
          <template v-for="(group, gi) in sections" :key="gi">
            <tr v-if="group.section">
              <td :colspan="panel.fields.length * columns.length + panel.row_columns.length + 1" style="background: #fafbfd; color: #6b7686; font-size: 12.5px">
                {{ group.section }}
              </td>
            </tr>
            <tr v-for="row in group.rows" :key="row.row_id">
              <td class="sticky-col row-head">{{ row.name }}</td>
              <template v-for="f in panel.fields" :key="f.field_key">
                <td v-for="col in columns" :key="col.dim_key" class="cell">
                  <ValueCell
                    :cell="cellOf(row, f.field_key, col.dim_key)"
                    :unit="f.unit"
                    :readonly="!canEdit || col.readonly"
                    :pending="isPending(row, f.field_key, col.dim_key)"
                    @save="(c) => save(row, f.field_key, col.dim_key, c)"
                  />
                </td>
              </template>
              <td v-for="rc in panel.row_columns" :key="rc.field_key" class="cell">
                <select
                  v-if="rc.options?.length"
                  :value="textOf(row, rc.field_key, rc.dim_key)"
                  :disabled="!canEdit || !panel.editable"
                  @change="saveText(row, rc.field_key, rc.dim_key, ($event.target as HTMLSelectElement).value)"
                >
                  <option value="">—</option>
                  <option v-for="o in rc.options" :key="o.value" :value="o.value">{{ o.label }}</option>
                </select>
                <input
                  v-else
                  class="mini-input"
                  :value="textOf(row, rc.field_key, rc.dim_key)"
                  :readonly="!canEdit || !panel.editable"
                  @change="saveText(row, rc.field_key, rc.dim_key, ($event.target as HTMLInputElement).value)"
                />
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>