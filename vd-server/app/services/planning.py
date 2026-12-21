"""开发策划聚合读写（v2 值层：form_value + form_row）。

页面装配放在后端一次给全（约 200 行数据），避免前端 10+ 个请求串行 + 互相依赖。
数据落点：
- 项目级 22 字段       → form_value 逻辑域 project.profile（sub_key = ''）
- 子项目前后悬架方案   → form_value 逻辑域 planning.sub_project（sub_key = sub_project.id）
- 整车参数及配置       → form_value 逻辑域 planning.vehicle_param（sub_key = sub_project.id）
- 调校策划行           → form_row  逻辑域 planning.tuning（data 里含 domain/seq/detail…）
- 工作阶段/进程管控清单 → form_row  逻辑域 planning.checklist（data.items 是事项数组）
- 项目节点             → form_row  逻辑域 planning.milestone（row_key = sub_project.id）
- 支撑文件             → form_row  逻辑域 planning.file
"""

from __future__ import annotations

import copy
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import FormRow, Project, Revision, SubProject, new_id
from app.schemas import (
    ChecklistItemOut,
    ChecklistOut,
    FileOut,
    MilestoneItemOut,
    PlanningView,
    ProfileOut,
    RevisionOut,
    SubProjectOut,
    TuningPlanDetailOut,
    TuningPlanOut,
    VehicleParamOut,
)
from app.services import formstore as fs
from app.services import versioning as vs

PROCESS_ITEM_CODES: dict[str, list[str]] = {
    stage_code: [code for code, _label in docs] for stage_code, _label, docs in C.PROCESS_CONTROL_STAGES
}

PROFILE_FIELDS = [
    "brand_code",
    "series",
    "is_export",
    "sales_region",
    "product_director",
    "rd_manager",
    "project_manager",
    "perf_manager",
    "project_type",
    "project_type_note",
    "change_points",
    "background",
    "driving_style",
    "market_position",
    "perf_improve_flag",
    "perf_improve_note",
]

VEHICLE_PARAM_NUMERIC = {
    "wheelbase_mm",
    "front_axle_load_half_kg",
    "rear_axle_load_half_kg",
    "design_mass_half_kg",
    "front_axle_ratio_pct",
    "cg_height_mm",
    "cg_y_mm",
    "inertia_iyy",
    "inertia_izz",
    "ydi",
    "pdi",
    "rear_steer_max_angle",
    "accel_0_100_s",
    "ev_range_km",
}

VEHICLE_PARAM_TEXT = {
    "track_width_text",
    "steering_supplier",
    "steering_type",
    "rear_steer_supplier",
    "rear_steer_type",
    "energy_type",
    "drive_type",
    "mount_layout_front",
    "mount_type_front",
    "hydraulic_mount_pos_front",
    "mount_layout_rear",
    "mount_type_rear",
    "hydraulic_mount_pos_rear",
}

SUB_PROJECT_FIELDS = {"front_scheme_id", "rear_scheme_id", "remark"}

TUNING_SCALAR_FIELDS = [
    "result_kind",
    "result_ref_project_id",
    "result_ref_sub_project_id",
    "result_note",
    "logic_note",
]

DETAIL_FIELDS = set(TuningPlanDetailOut.model_fields.keys())


def revision_out(rev: Revision | None, *, editable: bool = False) -> RevisionOut:
    if rev is None:
        raise vs.RevisionNotFound("版本不存在")
    data = RevisionOut.model_validate(rev)
    data.is_editable = editable and rev.status == C.REV_DRAFT
    return data


def _data(row: FormRow | None) -> dict:
    return dict(row.data or {}) if row is not None else {}


# ------------------------------------------------------------------ 读
def get_planning_view(session: Session, project_id: str, revision: str | None = None) -> PlanningView:
    project = session.get(Project, project_id)
    if project is None:
        raise LookupError("项目不存在")

    rev = vs.resolve_revision(session, C.SCOPE_PROJECT, project_id, revision)
    if rev is None:
        raise vs.RevisionNotFound("项目还没有任何版本，请先初始化")

    return PlanningView(
        revision=revision_out(rev, editable=True),
        project={"id": project.id, "code": project.code, "name": project.name, "platform_id": project.platform_id},
        profile=_profile_out(session, rev.id),
        files=_files_out(session, rev.id),
        sub_projects=_load_sub_projects(session, project_id, rev.id),
    )


def _profile_out(session: Session, revision_id: str) -> ProfileOut | None:
    rows = fs.get_form_values(session, revision_id, C.DOMAIN_PROJECT_PROFILE)
    if not rows:
        return None

    def txt(key: str) -> str | None:
        return fs.decode_text(rows.get(key))

    return ProfileOut(
        id=revision_id,
        brand_code=txt("brand_code"),
        series=txt("series"),
        is_export=fs.decode_bool(rows.get("is_export")),
        sales_region=txt("sales_region"),
        product_director=txt("product_director"),
        rd_manager=txt("rd_manager"),
        project_manager=txt("project_manager"),
        perf_manager=txt("perf_manager"),
        project_type=txt("project_type"),
        project_type_note=txt("project_type_note"),
        change_points=txt("change_points"),
        background=txt("background"),
        driving_style=txt("driving_style"),
        market_position=txt("market_position"),
        perf_improve_flag=fs.decode_bool(rows.get("perf_improve_flag")),
        perf_improve_note=txt("perf_improve_note"),
        perf_improve_directions=fs.decode_list(rows.get("perf_improve_directions")),
    )


def _vehicle_param_out(session: Session, revision_id: str, sub_project_id: str) -> VehicleParamOut | None:
    rows = fs.get_form_values(session, revision_id, C.DOMAIN_VEHICLE_PARAM, sub_project_id)
    if not rows:
        return None
    data: dict = {}
    for key in VEHICLE_PARAM_NUMERIC:
        data[key] = fs.decode_num(rows.get(key))
    for key in VEHICLE_PARAM_TEXT:
        data[key] = fs.decode_text(rows.get(key))
    return VehicleParamOut(**data)


def _files_out(session: Session, revision_id: str) -> list[FileOut]:
    rows = fs.list_form_rows(session, revision_id, C.DOMAIN_FILE)
    rows.sort(key=lambda r: ((r.data or {}).get("seq") or 0, r.id))
    result: list[FileOut] = []
    for row in rows:
        data = row.data or {}
        result.append(
            FileOut(
                id=row.row_key,
                sub_project_id=data.get("sub_project_id"),
                file_type=data.get("file_type"),
                file_no=data.get("file_no"),
                file_name=data.get("file_name"),
                attachment_id=data.get("attachment_id"),
            )
        )
    return result


def _load_sub_projects(session: Session, project_id: str, revision_id: str) -> list[SubProjectOut]:
    subs = list(
        session.execute(
            select(SubProject).where(SubProject.project_id == project_id).order_by(SubProject.seq)
        ).scalars()
    )
    if not subs:
        return []

    tuning_rows = fs.list_form_rows(session, revision_id, C.DOMAIN_TUNING)
    checklist_rows = fs.list_form_rows(session, revision_id, C.DOMAIN_CHECKLIST)
    milestone_rows = fs.list_form_rows(session, revision_id, C.DOMAIN_MILESTONE)

    result: list[SubProjectOut] = []
    for sub in subs:
        sub_profile = fs.get_form_values(session, revision_id, C.DOMAIN_SUB_PROJECT, sub.id)
        plans = sorted(
            (r for r in tuning_rows if r.sub_key == sub.id),
            key=lambda r: ((r.data or {}).get("seq") or 0, r.id),
        )
        checklists = sorted(
            (r for r in checklist_rows if r.sub_key == sub.id),
            key=lambda r: ((r.data or {}).get("seq") or 0, r.id),
        )
        milestone = next((r for r in milestone_rows if r.sub_key == sub.id), None)
        dto = SubProjectOut(
            id=sub.id,
            name=sub.name,
            platform_id=sub.platform_id,
            seq=sub.seq,
            front_scheme_id=fs.decode_text(sub_profile.get("front_scheme_id")),
            rear_scheme_id=fs.decode_text(sub_profile.get("rear_scheme_id")),
            vehicle_param=_vehicle_param_out(session, revision_id, sub.id),
            tuning_plans=[_plan_out(r) for r in plans],
            checklists=[_checklist_out(r) for r in checklists],
            milestones=_milestone_out(milestone),
        )
        result.append(dto)
    return result


def _plan_out(row: FormRow) -> TuningPlanOut:
    data = row.data or {}
    detail_raw = data.get("detail") if isinstance(data.get("detail"), dict) else {}
    detail = TuningPlanDetailOut(**{k: v for k, v in detail_raw.items() if k in DETAIL_FIELDS})
    return TuningPlanOut(
        id=row.row_key,
        domain=data.get("domain") or "",
        seq=int(data.get("seq") or 0),
        result_kind=data.get("result_kind"),
        result_ref_project_id=data.get("result_ref_project_id"),
        result_ref_sub_project_id=data.get("result_ref_sub_project_id"),
        result_note=data.get("result_note"),
        logic_note=data.get("logic_note"),
        detail=detail,
    )


def _checklist_out(row: FormRow) -> ChecklistOut:
    data = row.data or {}
    items = [
        ChecklistItemOut(
            item_code=item.get("item_code"),
            state=item.get("state"),
            ref_sub_project_id=item.get("ref_sub_project_id"),
            note=item.get("note"),
        )
        for item in (data.get("items") or [])
        if isinstance(item, dict) and item.get("item_code")
    ]
    items.sort(key=lambda i: i.item_code)
    return ChecklistOut(
        id=row.row_key,
        kind=data.get("kind") or "work_stage",
        stage_code=data.get("stage_code"),
        category=data.get("category"),
        items=items,
    )


def _milestone_out(row: FormRow | None) -> list[MilestoneItemOut]:
    if row is None:
        return []
    data = row.data or {}
    result: list[MilestoneItemOut] = []
    for node_code, _label in C.MILESTONE_NODES:
        entry = data.get(node_code)
        if not isinstance(entry, dict):
            entry = {}
        date_raw = entry.get("date_value")
        try:
            date_value = date.fromisoformat(date_raw) if isinstance(date_raw, str) and date_raw else None
        except ValueError:
            date_value = None
        result.append(
            MilestoneItemOut(
                node_code=node_code,
                state=entry.get("state"),
                date_value=date_value,
                ref_sub_project_id=entry.get("ref_sub_project_id"),
            )
        )
    return result


# ------------------------------------------------------------------ 初始化 / 写
def _seed_sub_defaults(session: Session, revision_id: str, sub_project_id: str) -> None:
    """新子项目的骨架：1 张工作阶段清单 + 6 张进程管控清单 + 10 个节点。"""
    fs.upsert_form_row(
        session,
        revision_id,
        C.DOMAIN_CHECKLIST,
        sub_project_id,
        new_id(),
        {
            "kind": "work_stage",
            "stage_code": None,
            "category": None,
            "seq": 0,
            "items": [
                {"item_code": code, "state": None, "ref_sub_project_id": None, "note": None}
                for code, _label in C.WORK_STAGE_ITEMS
            ],
        },
        sort_no=0,
    )
    for idx, (stage_code, _label, docs) in enumerate(C.PROCESS_CONTROL_STAGES):
        fs.upsert_form_row(
            session,
            revision_id,
            C.DOMAIN_CHECKLIST,
            sub_project_id,
            new_id(),
            {
                "kind": "process_control",
                "stage_code": stage_code,
                "category": None,
                "seq": idx + 1,
                "items": [
                    {"item_code": code, "state": None, "ref_sub_project_id": None, "note": None}
                    for code, _label in docs
                ],
            },
            sort_no=idx + 1,
        )
    fs.upsert_form_row(
        session,
        revision_id,
        C.DOMAIN_MILESTONE,
        sub_project_id,
        sub_project_id,
        {node_code: {"state": None, "date_value": None, "ref_sub_project_id": None} for node_code, _ in C.MILESTONE_NODES},
        sort_no=0,
    )


def init_project_structure(session: Session, project: Project, revision_id: str, sub_project_names: list[str]) -> None:
    """项目创建时铺好子项目、20+6 张清单、10 个节点行，前端进页面就有完整骨架。"""
    for idx, name in enumerate(sub_project_names):
        sub = SubProject(
            id=new_id(),
            project_id=project.id,
            name=name,
            platform_id=project.platform_id,
            seq=idx,
        )
        session.add(sub)
        session.flush()
        _seed_sub_defaults(session, revision_id, sub.id)
    session.flush()


def add_sub_project(session: Session, project: Project, revision_id: str, name: str, seq: int) -> SubProject:
    sub = SubProject(id=new_id(), project_id=project.id, name=name, platform_id=project.platform_id, seq=seq)
    session.add(sub)
    session.flush()
    _seed_sub_defaults(session, revision_id, sub.id)
    session.flush()
    return sub


def upsert_profile(
    session: Session,
    revision_id: str,
    project_id: str,
    patch: dict,
    directions: list[str] | None = None,
) -> None:
    values = {key: value for key, value in patch.items() if key in PROFILE_FIELDS}
    if directions is not None:
        values["perf_improve_directions"] = list(dict.fromkeys(directions))
    if values:
        fs.set_form_values(session, revision_id, C.DOMAIN_PROJECT_PROFILE, "", values)


def upsert_vehicle_param(session: Session, revision_id: str, sub_project_id: str, patch: dict) -> None:
    # PATCH 语义：只写提交了的字段，None 跳过（不整包覆盖）
    values = {
        key: value
        for key, value in patch.items()
        if (key in VEHICLE_PARAM_NUMERIC or key in VEHICLE_PARAM_TEXT) and value is not None
    }
    if values:
        fs.set_form_values(session, revision_id, C.DOMAIN_VEHICLE_PARAM, sub_project_id, values)


def upsert_sub_project_profile(session: Session, revision_id: str, sub_project_id: str, patch: dict) -> None:
    values = {key: value for key, value in patch.items() if key in SUB_PROJECT_FIELDS}
    if values:
        fs.set_form_values(session, revision_id, C.DOMAIN_SUB_PROJECT, sub_project_id, values)


# ------------------------------------------------------------------ 调校策划行（form_row）
def _detail_dict(detail) -> dict:
    if detail is None:
        return {}
    data = detail.model_dump(exclude_unset=True) if hasattr(detail, "model_dump") else dict(detail)
    return {k: v for k, v in data.items() if k in DETAIL_FIELDS}


def add_tuning_plan(session: Session, revision_id: str, sub_project_id: str, payload) -> str:
    row_key = new_id()
    data = {
        "domain": payload.domain,
        "seq": payload.seq,
        "result_kind": payload.result_kind,
        "result_ref_project_id": payload.result_ref_project_id,
        "result_ref_sub_project_id": payload.result_ref_sub_project_id,
        "result_note": payload.result_note,
        "logic_note": payload.logic_note,
        "detail": _detail_dict(payload.detail),
    }
    sort_no = fs.next_sort_no(session, revision_id, C.DOMAIN_TUNING, sub_project_id)
    fs.upsert_form_row(session, revision_id, C.DOMAIN_TUNING, sub_project_id, row_key, data, sort_no=sort_no)
    return row_key


def _find_tuning_row(session: Session, revision_id: str, plan_id: str) -> FormRow | None:
    return session.execute(
        select(FormRow).where(
            FormRow.revision_id == revision_id,
            FormRow.form_key == C.DOMAIN_TUNING,
            FormRow.row_key == plan_id,
        )
    ).scalar_one_or_none()


def update_tuning_plan(session: Session, revision_id: str, plan_id: str, payload) -> FormRow:
    row = _find_tuning_row(session, revision_id, plan_id)
    if row is None:
        raise LookupError("调校策划行不存在")
    data = copy.deepcopy(row.data or {})
    for field in TUNING_SCALAR_FIELDS:
        value = getattr(payload, field)
        if value is not None:
            data[field] = value
    if payload.seq is not None:
        data["seq"] = payload.seq
    if payload.detail is not None:
        detail = dict(data.get("detail") or {})
        detail.update(_detail_dict(payload.detail))
        data["detail"] = detail
    row.data = data
    row.version = (row.version or 1) + 1
    session.flush()
    return row


def delete_tuning_plan(session: Session, revision_id: str, plan_id: str) -> None:
    row = _find_tuning_row(session, revision_id, plan_id)
    if row is None:
        raise LookupError("调校策划行不存在")
    session.delete(row)
    session.flush()


# ------------------------------------------------------------------ 清单 / 节点
def find_checklist_row(session: Session, checklist_id: str) -> FormRow | None:
    """checklist_id 即 form_row.row_key；升版克隆保留 row_key，所以优先取草稿那条。"""
    rows = list(
        session.execute(
            select(FormRow).where(
                FormRow.form_key == C.DOMAIN_CHECKLIST, FormRow.row_key == checklist_id
            )
        ).scalars()
    )
    if not rows:
        return None
    for row in rows:
        rev = session.get(Revision, row.revision_id)
        if rev is not None and rev.status == C.REV_DRAFT:
            return row
    return rows[0]


def checklist_project_id(session: Session, row: FormRow) -> str:
    sub = session.get(SubProject, row.sub_key)
    if sub is None:
        raise LookupError("子项目不存在")
    return sub.project_id


def update_checklist_item(
    session: Session,
    checklist_id: str,
    item_code: str,
    *,
    state: str | None = None,
    ref_sub_project_id: str | None = None,
    note: str | None = None,
) -> str | None:
    row = find_checklist_row(session, checklist_id)
    if row is None:
        raise LookupError("清单不存在")
    data = copy.deepcopy(row.data or {})
    items = data.setdefault("items", [])
    item = next((i for i in items if isinstance(i, dict) and i.get("item_code") == item_code), None)
    if item is None:
        item = {"item_code": item_code, "state": None, "ref_sub_project_id": None, "note": None}
        items.append(item)
    if state is not None:
        item["state"] = state
    item["ref_sub_project_id"] = ref_sub_project_id
    item["note"] = note
    row.data = data
    row.version = (row.version or 1) + 1
    session.flush()
    return item.get("state")


def assume_same(session: Session, checklist_id: str, item_codes: list[str], source_sub_project_id: str) -> None:
    """一键视同：批量写 state=same + 来源子项目。"""
    row = find_checklist_row(session, checklist_id)
    if row is None:
        raise LookupError("清单不存在")
    codes = set(item_codes)
    data = copy.deepcopy(row.data or {})
    for item in data.get("items") or []:
        if isinstance(item, dict) and item.get("item_code") in codes:
            item["state"] = "same"
            item["ref_sub_project_id"] = source_sub_project_id
    row.data = data
    row.version = (row.version or 1) + 1
    session.flush()


def update_milestone(
    session: Session,
    revision_id: str,
    sub_project_id: str,
    node_code: str,
    *,
    state: str | None = None,
    date_value: date | None = None,
    ref_sub_project_id: str | None = None,
) -> str | None:
    row = fs.get_form_row(session, revision_id, C.DOMAIN_MILESTONE, sub_project_id, sub_project_id)
    data = copy.deepcopy(row.data or {}) if row is not None else {}
    entry = dict(data.get(node_code) or {"state": None, "date_value": None, "ref_sub_project_id": None})
    if state is not None:
        entry["state"] = state
    entry["date_value"] = date_value.isoformat() if date_value else None
    entry["ref_sub_project_id"] = ref_sub_project_id
    data[node_code] = entry
    fs.upsert_form_row(
        session,
        revision_id,
        C.DOMAIN_MILESTONE,
        sub_project_id,
        sub_project_id,
        data,
        sort_no=row.sort_no if row is not None else 0,
    )
    return entry.get("state")


def current_pin(session: Session, revision_id: str):
    return vs.find_ref(session, revision_id, C.SCOPE_PROJECT)