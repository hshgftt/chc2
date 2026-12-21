/** 后端契约（与 app/schemas.py 一一对应）。
 *  真实项目建议由 openapi-typescript 从 /openapi.json 生成；这里手写一份，
 *  好处是能看见"前端到底依赖哪些字段"，改后端时改这里会立刻报错。
 */

export type ValueForm =
  | 'plain' | 'lte' | 'gte' | 'pm'
  | 'range_closed' | 'range_lo_open' | 'range_hi_open'
  | 'formula_gte' | 'text'

export type PanelLayout =
  | 'metric_by_dim'
  | 'field_by_dim'
  | 'sources'
  | 'form'
  | 'vehicle_compare'
  | 'docs'
  | 'placeholder'

export interface Revision {
  id: string
  scope_type: 'platform' | 'project' | 'sub_project'
  scope_id: string
  rev_no: number
  /** pending_review 预留给二期审批流，当前不可写 */
  status: 'draft' | 'pending_review' | 'published'
  reason?: string | null
  based_on_revision_id?: string | null
  published_at?: string | null
  is_editable: boolean
}

/** 目标定义对开发策划的引用：follow_latest（跟随最新已发布）或 pinned（钉住某个已发布版） */
export interface RefPin {
  revision_id: string | null
  rev_no: number | null
  pinned: boolean
  /** 跟随最新时，上游开发策划发布过比上次确认更新的版本 → 提示用户 */
  stale: boolean
}

export interface Column {
  dim_key: string
  label: string
  role?: string | null
  sort_no: number
  readonly: boolean
  stage_code?: string | null
  source_id?: string | null
}

export interface FieldDef {
  field_key: string
  label: string
  unit?: string | null
  value_type: 'number' | 'text' | 'enum'
  direction?: string | null
  sort_no: number
  source?: 'external' | 'local'
}

export interface Cell {
  value_form: ValueForm
  num_min?: number | null
  num_max?: number | null
  text_value?: string | null
  /** 乐观锁版本：写回时原样带回 version，服务端冲突返回 409 STALE_VERSION */
  version?: number | null
  updated_by?: string | null
  updated_at?: string | null
}

export interface PageRow {
  row_id: string
  row_key: string
  name: string
  section_key: string
  unit?: string | null
  direction: 'min' | 'max'
  sort_no: number
  attrs: Record<string, unknown>
  /** key = `${field_key}|${dim_key}` */
  values: Record<string, Cell>
  verdict?: string | null
  verdict_basis?: Record<string, unknown> | null
}

export interface Panel {
  key: string
  label: string
  layout: PanelLayout
  module_key?: string | null
  editable: boolean
  columns: Column[]
  fields: FieldDef[]
  rows: PageRow[]
  /** 每行附带的治理列：受控等级 / 指标类型 / 达成确认 */
  row_columns: Array<{
    field_key: string
    label: string
    form: string
    dim_key: string
    options?: Array<{ value: string; label: string }>
  }>
  /** 表单、文档、对比类面板的骨架 */
  meta: Record<string, any>
  hint?: string | null
}

/** 表单字段（基本信息 / 设计原则 / 仿真方案） */
export interface FormField {
  field_key: string
  label: string
  form: 'text' | 'textarea' | 'select' | 'date' | 'number'
  unit?: string | null
  options: Array<{ value: string; label: string }>
  readonly: boolean
  placeholder?: string | null
}

export interface PageView {
  page_key: string
  title: string
  revision: Revision
  ref_pin?: RefPin | null
  sub_project?: { id: string; name: string; project_id: string; platform_id?: string | null } | null
  platform?: { id: string; code: string; name: string } | null
  sources: Record<string, SourceItem[]>
  project_derived: Record<string, number | string | null>
  panels: Panel[]
  notes: NoteItem[]
}

/** 表单值一格 */
export interface FormValueIn {
  page_key: string
  section_key: string
  field_key: string
  value_text: string | null
  version?: number | null
}

export interface SourceItem {
  source_id: string
  role: 'base' | 'base_other' | 'core' | 'market' | 'other'
  seq: number
  vehicle_id?: string | null
  label?: string | null
  full_name?: string | null
  attachment_id?: string | null
}

export interface NoteItem {
  id: string
  note_type: string
  panel_key?: string | null
  row_id?: string | null
  content?: string | null
  attachment_id?: string | null
}

/** 一次提交的最小单位：一格 */
export interface CellIn {
  row_id: string
  field_key: string
  dim_key: string
  value_form: ValueForm
  num_min?: number | null
  num_max?: number | null
  text_value?: string | null
  /** 服务端该格当前版本；带上去做乐观锁校验 */
  version?: number | null
}

/** 409 STALE_VERSION 冲突明细 */
export interface ConflictItem {
  row_id?: string
  field_key?: string
  dim_key?: string
  form_key?: string
  section_key?: string
  expected_version?: number | null
  current_version?: number | null
  updated_by?: string | null
  updated_at?: string | null
}

export type ScopeType = 'platform' | 'project' | 'sub_project'

/** 二期：审批单 */
export interface Approval {
  id: string
  revision_id: string
  scope_type: ScopeType
  scope_id: string
  scope_label: string
  rev_no: number | null
  revision_status: string | null
  status: 'pending' | 'approved' | 'rejected' | 'cancelled'
  status_label: string
  reason: string | null
  comment: string | null
  submitted_by: string | null
  submitted_by_name: string | null
  submitted_at: string | null
  decided_by: string | null
  decided_by_name: string | null
  decided_at: string | null
  decision_comment: string | null
  can_decide: boolean
}

/** 二期：用户 / 权限 / 成员 */
export interface UserAccount {
  id: string
  employee_no: string
  name: string
  email?: string | null
  is_admin: boolean
  status: string
}

export interface Permissions {
  user_id: string
  employee_no: string
  name: string
  is_admin: boolean
  roles: string[]
  role_labels: string[]
  can_view: boolean
  can_edit: boolean
  can_submit: boolean
  can_approve: boolean
  can_manage: boolean
}

export interface Member {
  id: string
  scope_type: ScopeType
  scope_id: string
  user_id: string
  user_name: string | null
  employee_no: string | null
  email: string | null
  role: string
  role_label: string
  domain_key: string
  created_at: string | null
}

/** 二期：通知 / 提醒规则 / 审计 */
export interface NotificationItem {
  id: string
  user_id: string
  scope_type: ScopeType
  scope_id: string
  event_type: string
  title: string
  body: string | null
  link: string | null
  payload: Record<string, unknown>
  channel: string
  status: string
  attempts: number
  sent_at: string | null
  read_at: string | null
  error: string | null
  created_at: string | null
}

export interface ReminderRule {
  id: string
  scope_type: ScopeType
  scope_id: string
  rule_type: string
  rule_label: string
  target_key: string
  offset_days: number
  channel: string
  enabled: boolean
  created_at: string | null
}

export interface AuditEvent {
  id: string
  event_type: string
  actor_id: string | null
  actor_name: string | null
  target_type: string
  target_id: string | null
  scope_type: string | null
  scope_id: string | null
  summary: string | null
  payload: Record<string, unknown>
  created_at: string | null
}

export interface SubmitResult {
  revision: Revision
  approval: Approval
}

export interface ApprovalDecisionResult {
  revision: Revision
  next_draft?: Revision | null
  approval: Approval
}

export interface SourceIn {
  role: SourceItem['role']
  seq: number
  vehicle_id?: string | null
  attachment_id?: string | null
}

/* ---------------------------------------------------------------- 开发策划 */
export interface VehicleParam {
  wheelbase_mm?: number | null
  track_width_text?: string | null
  front_axle_load_half_kg?: number | null
  rear_axle_load_half_kg?: number | null
  design_mass_half_kg?: number | null
  front_axle_ratio_pct?: number | null
  cg_height_mm?: number | null
  cg_y_mm?: number | null
  inertia_iyy?: number | null
  inertia_izz?: number | null
  ydi?: number | null
  pdi?: number | null
  steering_supplier?: string | null
  steering_type?: string | null
  rear_steer_supplier?: string | null
  rear_steer_type?: string | null
  rear_steer_max_angle?: number | null
  energy_type?: string | null
  drive_type?: string | null
  accel_0_100_s?: number | null
  ev_range_km?: number | null
  mount_layout_front?: string | null
  mount_type_front?: string | null
  hydraulic_mount_pos_front?: string | null
  mount_layout_rear?: string | null
  mount_type_rear?: string | null
  hydraulic_mount_pos_rear?: string | null
}

export interface TuningPlan {
  id: string
  domain: string
  seq: number
  result_kind?: string | null
  result_ref_project_id?: string | null
  result_ref_sub_project_id?: string | null
  result_note?: string | null
  logic_note?: string | null
  detail: Record<string, string | null>
}

export interface ChecklistItem {
  item_code: string
  state?: 'yes' | 'no' | 'same' | 'na' | null
  ref_sub_project_id?: string | null
  note?: string | null
}

export interface Checklist {
  id: string
  kind: 'work_stage' | 'process_control'
  stage_code?: string | null
  category?: string | null
  items: ChecklistItem[]
}

export interface MilestoneItem {
  node_code: string
  state?: 'date' | 'same' | 'na' | null
  date_value?: string | null
  ref_sub_project_id?: string | null
}

export interface SubProject {
  id: string
  name: string
  platform_id?: string | null
  seq: number
  front_scheme_id?: string | null
  rear_scheme_id?: string | null
  vehicle_param?: VehicleParam | null
  tuning_plans: TuningPlan[]
  checklists: Checklist[]
  milestones: MilestoneItem[]
}

export interface ProjectProfile {
  id: string
  brand_code?: string | null
  series?: string | null
  is_export?: boolean | null
  sales_region?: string | null
  product_director?: string | null
  rd_manager?: string | null
  project_manager?: string | null
  perf_manager?: string | null
  project_type?: string | null
  project_type_note?: string | null
  change_points?: string | null
  background?: string | null
  driving_style?: string | null
  market_position?: string | null
  perf_improve_flag?: boolean | null
  perf_improve_note?: string | null
  perf_improve_directions: string[]
}

export interface PlanningView {
  revision: Revision
  project: { id: string; code: string; name: string; platform_id?: string | null }
  profile?: ProjectProfile | null
  files: Array<Record<string, unknown>>
  sub_projects: SubProject[]
}

export interface ProjectSummary {
  id: string
  code: string
  name: string
  platform_id?: string | null
  draft_rev_no: number | null
  published_rev_no: number | null
}

/* ---------------------------------------------------------------- 基础数据 */
export interface Brand { code: string; name: string; sort_no: number }
export interface Platform {
  id: string
  code: string
  name: string
  platform_type?: string | null
  has_high_low: boolean
  external_platform_id?: number | null
  status: string
}
export interface Scheme {
  id: string
  domain: string
  category: string
  scheme_type?: string | null
  scheme_name: string
  track_width_text?: string | null
}
export interface Vehicle {
  id: string
  full_name: string
  brand?: string | null
  model?: string | null
  model_year?: string | null
}

export interface CatalogItem { code: string; label: string }

/** 体系常量：由 GET /meta/catalog 下发，前端不抄一份 */
export interface Catalog {
  work_stage_items: CatalogItem[]
  process_control_stages: Array<{ code: string; label: string; items: CatalogItem[] }>
  milestone_nodes: CatalogItem[]
  stages: CatalogItem[]
  tuning_domains: CatalogItem[]
  tuning_result_kinds: CatalogItem[]
  market_positions: string[]
  check_states: string[]
  project_categories: string[]
  perf_improve_directions: CatalogItem[]
  damper_types: string[]
  field_forms: ValueForm[]
}