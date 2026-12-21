"""对外契约（Pydantic v2）。数值统一 float 出参、Decimal 入库。"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ 字典层
class BrandOut(ORMBase):
    code: str
    name: str
    sort_no: int = 0


class PlatformOut(ORMBase):
    id: str
    code: str
    name: str
    platform_type: str | None = None
    has_high_low: bool = False
    external_platform_id: int | None = None
    status: str = "active"


class SchemeOut(ORMBase):
    id: str
    domain: str
    category: str
    scheme_type: str | None = None
    scheme_name: str
    track_width_text: str | None = None


class DamperTypeOut(ORMBase):
    damper_type: str


class VehicleOut(ORMBase):
    id: str
    full_name: str
    brand: str | None = None
    model: str | None = None
    model_year: str | None = None


# ------------------------------------------------------------------ 结构层
class FieldOut(ORMBase):
    field_key: str
    label: str
    unit: str | None = None
    value_type: str = "number"
    direction: str | None = None
    sort_no: int = 0
    source: str = "external"


class FieldPatch(BaseModel):
    """本地覆盖：改显示名/单位/方向/启停，不动接口基线。"""

    label: str | None = None
    unit: str | None = None
    direction: str | None = None
    is_active: bool | None = None


class FieldIn(BaseModel):
    """本地补录一个接口没有的字段。"""

    module_key: str
    field_key: str
    label: str
    unit: str | None = None
    value_type: str = "number"
    direction: str | None = None


class StructureRowOut(BaseModel):
    row_id: str
    module_key: str
    section_key: str
    row_key: str
    name: str
    attrs: dict


class StructureSyncIn(BaseModel):
    data: dict


# ------------------------------------------------------------------ 版本
class RevisionOut(ORMBase):
    id: str
    scope_type: str
    scope_id: str
    rev_no: int
    status: str
    reason: str | None = None
    based_on_revision_id: str | None = None
    published_at: datetime | None = None
    is_editable: bool = False


class PublishIn(BaseModel):
    reason: str | None = None


class RefPinIn(BaseModel):
    # None = 取消钉住，回到「跟随最新已发布（活表）」
    ref_revision_id: str | None = None


# ------------------------------------------------------------------ 开发策划
class ProfilePatch(BaseModel):
    brand_code: str | None = None
    series: str | None = None
    is_export: bool | None = None
    sales_region: str | None = None
    product_director: str | None = None
    rd_manager: str | None = None
    project_manager: str | None = None
    perf_manager: str | None = None
    project_type: str | None = None
    project_type_note: str | None = None
    change_points: str | None = None
    background: str | None = None
    driving_style: str | None = None
    market_position: str | None = None
    perf_improve_flag: bool | None = None
    perf_improve_note: str | None = None
    perf_improve_directions: list[str] | None = None


class ProfileOut(ORMBase):
    id: str
    brand_code: str | None = None
    series: str | None = None
    is_export: bool | None = None
    sales_region: str | None = None
    product_director: str | None = None
    rd_manager: str | None = None
    project_manager: str | None = None
    perf_manager: str | None = None
    project_type: str | None = None
    project_type_note: str | None = None
    change_points: str | None = None
    background: str | None = None
    driving_style: str | None = None
    market_position: str | None = None
    perf_improve_flag: bool | None = None
    perf_improve_note: str | None = None
    perf_improve_directions: list[str] = []


class VehicleParamOut(ORMBase):
    wheelbase_mm: float | None = None
    track_width_text: str | None = None
    front_axle_load_half_kg: float | None = None
    rear_axle_load_half_kg: float | None = None
    design_mass_half_kg: float | None = None
    front_axle_ratio_pct: float | None = None
    cg_height_mm: float | None = None
    cg_y_mm: float | None = None
    inertia_iyy: float | None = None
    inertia_izz: float | None = None
    ydi: float | None = None
    pdi: float | None = None
    steering_supplier: str | None = None
    steering_type: str | None = None
    rear_steer_supplier: str | None = None
    rear_steer_type: str | None = None
    rear_steer_max_angle: float | None = None
    energy_type: str | None = None
    drive_type: str | None = None
    accel_0_100_s: float | None = None
    ev_range_km: float | None = None
    mount_layout_front: str | None = None
    mount_type_front: str | None = None
    hydraulic_mount_pos_front: str | None = None
    mount_layout_rear: str | None = None
    mount_type_rear: str | None = None
    hydraulic_mount_pos_rear: str | None = None


class VehicleParamPatch(VehicleParamOut):
    pass


class TuningPlanDetailOut(BaseModel):
    damper_type: str | None = None
    valve_type: str | None = None
    valve_version: str | None = None
    supplier: str | None = None
    spring_type: str | None = None
    spring_supplier: str | None = None
    stabilizer_type: str | None = None
    stabilizer_supplier: str | None = None
    front_tire_spec: str | None = None
    front_supplier: str | None = None
    rear_tire_spec: str | None = None
    rear_supplier: str | None = None
    model: str | None = None
    hardware_supplier: str | None = None
    software_supplier: str | None = None


class TuningPlanOut(ORMBase):
    id: str
    domain: str
    seq: int
    result_kind: str | None = None
    result_ref_project_id: str | None = None
    result_ref_sub_project_id: str | None = None
    result_note: str | None = None
    logic_note: str | None = None
    detail: TuningPlanDetailOut = TuningPlanDetailOut()


class TuningPlanIn(BaseModel):
    domain: str
    seq: int = 0
    result_kind: str | None = None
    result_ref_project_id: str | None = None
    result_ref_sub_project_id: str | None = None
    result_note: str | None = None
    logic_note: str | None = None
    detail: TuningPlanDetailOut | None = None


class ChecklistItemOut(ORMBase):
    item_code: str
    state: str | None = None
    ref_sub_project_id: str | None = None
    note: str | None = None


class ChecklistOut(ORMBase):
    id: str
    kind: str
    stage_code: str | None = None
    category: str | None = None
    items: list[ChecklistItemOut] = []


class MilestoneItemOut(ORMBase):
    node_code: str
    state: str | None = None
    date_value: date | None = None
    ref_sub_project_id: str | None = None


class FileOut(ORMBase):
    id: str
    sub_project_id: str | None = None
    file_type: str | None = None
    file_no: str | None = None
    file_name: str | None = None
    attachment_id: str | None = None


class SubProjectOut(ORMBase):
    id: str
    name: str
    platform_id: str | None = None
    seq: int
    front_scheme_id: str | None = None
    rear_scheme_id: str | None = None
    vehicle_param: VehicleParamOut | None = None
    tuning_plans: list[TuningPlanOut] = []
    checklists: list[ChecklistOut] = []
    milestones: list[MilestoneItemOut] = []


class PlanningView(BaseModel):
    revision: RevisionOut
    project: dict
    profile: ProfileOut | None = None
    files: list[FileOut] = []
    sub_projects: list[SubProjectOut] = []


class SubProjectIn(BaseModel):
    name: str
    platform_id: str | None = None
    seq: int = 0
    front_scheme_id: str | None = None
    rear_scheme_id: str | None = None


class AssumeSameIn(BaseModel):
    item_codes: list[str] = Field(min_length=1)
    source_sub_project_id: str


# ------------------------------------------------------------------ 页面（视图 + 值）
class ColumnOut(BaseModel):
    dim_key: str
    label: str
    role: str | None = None
    sort_no: int = 0
    readonly: bool = False
    stage_code: str | None = None
    source_id: str | None = None


class CellOut(BaseModel):
    value_form: str
    num_min: float | None = None
    num_max: float | None = None
    text_value: str | None = None
    # 乐观锁：写回时原样带回 version，服务端校验冲突返回 409 STALE_VERSION
    version: int = 1
    updated_by: str | None = None
    updated_at: datetime | None = None


class RowOut(BaseModel):
    row_id: str
    row_key: str
    name: str
    section_key: str = ""
    unit: str | None = None
    direction: str = "max"
    sort_no: int = 0
    attrs: dict = {}
    values: dict[str, CellOut] = {}
    verdict: str | None = None
    verdict_basis: dict | None = None


class PanelOut(BaseModel):
    key: str
    label: str
    layout: str
    module_key: str | None = None
    editable: bool = True
    columns: list[ColumnOut] = []
    fields: list[FieldOut] = []
    rows: list[RowOut] = []
    # 每行附带的治理列（受控等级 / 指标类型 / 达成确认），值仍在 row.values 里
    row_columns: list[dict] = []
    # 表单类、文件类、对比类面板的骨架（字段清单、文档清单、对比口径）
    meta: dict = {}
    hint: str | None = None


class PageView(BaseModel):
    page_key: str
    title: str
    revision: RevisionOut
    ref_pin: dict | None = None
    sub_project: dict | None = None
    platform: dict | None = None
    sources: dict = {}
    project_derived: dict = {}
    panels: list[PanelOut] = []
    notes: list[dict] = []


class FormValueIn(BaseModel):
    page_key: str
    section_key: str = ""
    field_key: str
    value_text: str | None = None
    version: int | None = None


class FormBatchIn(BaseModel):
    items: list[FormValueIn]
    force: bool = False


class CellIn(BaseModel):
    row_id: str
    field_key: str
    dim_key: str
    value_form: str = "plain"
    num_min: float | None = None
    num_max: float | None = None
    text_value: str | None = None
    version: int | None = None


class CellBatchIn(BaseModel):
    items: list[CellIn]
    force: bool = False


class SourceIn(BaseModel):
    role: str
    seq: int = 1
    vehicle_id: str | None = None
    attachment_id: str | None = None


class NoteIn(BaseModel):
    page_key: str
    note_type: str = "summary"
    panel_key: str | None = None
    row_id: str | None = None
    content: str | None = None
    attachment_id: str | None = None


# ------------------------------------------------------------------ 二期：审批 / 权限 / 提醒 / 通知
class SubmitIn(BaseModel):
    reason: str | None = None
    comment: str | None = None


class DecisionIn(BaseModel):
    comment: str | None = None


class RestoreIn(BaseModel):
    from_revision_id: str


class MemberIn(BaseModel):
    scope_type: str
    scope_id: str
    user_id: str
    role: str
    domain_key: str = ""


class ReminderIn(BaseModel):
    scope_type: str
    scope_id: str
    rule_type: str = "node_due"
    target_key: str = ""
    offset_days: int = 0
    channel: str = "inapp"
    enabled: bool = True


class ReminderPatch(BaseModel):
    rule_type: str | None = None
    target_key: str | None = None
    offset_days: int | None = None
    channel: str | None = None
    enabled: bool | None = None


class RevisionsOut(BaseModel):
    revision: RevisionOut
    next_draft: RevisionOut | None = None