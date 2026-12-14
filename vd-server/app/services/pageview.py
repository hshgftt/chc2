"""页面装配：视图常量 + 结构行 + 值表 → 一个可直接渲染的 payload。

同一套代码服务两种面板：
- metric_by_dim：行=体系常量指标，列=维度（目标定义的主客观表）
- field_by_dim：行=平台结构实例（衬套/硬点…），列=字段×维度（平台模块）

页面换布局只改 views.py；指标增减只改结构层数据；两者都不动数据库。
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import (
    Brand,
    MetricValue,
    MilestoneItem,
    MilestonePlan,
    PageFormValue,
    PageNote,
    Platform,
    PlatformScheme,
    Project,
    ProjectProfile,
    Revision,
    RevisionRefPin,
    StructureField,
    StructureRow,
    SubProject,
    SubProjectProfile,
    VehicleParam,
    VehiclePartChoice,
    VehicleRef,
    VehicleSource,
    new_id,
)
from app.schemas import (
    CellIn,
    CellOut,
    ColumnOut,
    FieldOut,
    PageView,
    PanelOut,
    RowOut,
    SourceIn,
)
from app.services import verdict as vd
from app.services import versioning as vs
from app.services.planning import revision_out
from app.views import expand_columns, get_view


def _dec(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _cell_out(value: MetricValue) -> CellOut:
    return CellOut(
        value_form=value.value_form,
        num_min=float(value.num_min) if value.num_min is not None else None,
        num_max=float(value.num_max) if value.num_max is not None else None,
        text_value=value.text_value,
    )


def _vd_value(value: MetricValue) -> vd.Value:
    return vd.Value(form=value.value_form, num_min=value.num_min, num_max=value.num_max, text=value.text_value)


# ------------------------------------------------------------------ 读
def build_page(
    session: Session,
    page_key: str,
    sub_project_id: str,
    revision: str | None = None,
    ref_revision: str | None = None,
) -> PageView:
    view = get_view(page_key)
    sub = session.get(SubProject, sub_project_id)
    if sub is None:
        raise LookupError("子项目不存在")

    rev = vs.resolve_revision(session, C.SCOPE_SUB_TARGET, sub_project_id, revision or "current")
    if rev is None:
        rev = vs.require_draft(session, C.SCOPE_SUB_TARGET, sub_project_id, "current")

    sources = _load_sources(session, rev.id, sub_project_id)
    pin = session.get(RevisionRefPin, rev.id)
    effective_ref = ref_revision or (pin.ref_revision_id if pin else None)
    if effective_ref is None:
        published = vs.latest_published(session, C.SCOPE_PROJECT, sub.project_id)
        effective_ref = published.id if published else None

    panels = [
        _build_panel(session, view, panel, sub, rev, sources)
        for panel in view["panels"]
    ]

    return PageView(
        page_key=view["page_key"],
        title=view["title"],
        revision=revision_out(rev, editable=True),
        ref_pin=(
            {
                "revision_id": effective_ref,
                "rev_no": (session.get(Revision, effective_ref).rev_no if effective_ref else None),
                "pinned": pin is not None,
            }
            if effective_ref
            else None
        ),
        sub_project={"id": sub.id, "name": sub.name, "project_id": sub.project_id, "platform_id": sub.platform_id},
        sources=_sources_payload(sources),
        project_derived=_project_derived(session, sub, effective_ref),
        panels=panels,
        notes=_load_notes(session, rev.id, page_key),
    )


def _build_panel(
    session: Session,
    view: dict,
    panel: dict,
    sub: SubProject,
    rev: Revision,
    sources: list[dict],
) -> PanelOut:
    module_key = panel.get("module_key")
    if panel["layout"] == C.LAYOUT_SOURCES:
        return PanelOut(
            key=panel["key"],
            label=panel["label"],
            layout=C.LAYOUT_SOURCES,
            editable=True,
            columns=[ColumnOut(**col) for col in expand_columns(panel, sources)],
            fields=[],
            rows=[],
            hint=panel.get("hint"),
        )
    is_system = module_key in C.SYSTEM_MODULES.values()
    owner_key = C.SYSTEM_OWNER_KEY if is_system else (sub.platform_id or "")
    return _build_value_panel(session, panel, owner_key, rev, sources)


def _build_value_panel(
    session: Session,
    panel: dict,
    owner_key: str,
    rev: Revision,
    sources: list[dict],
) -> PanelOut:
    """行=结构行、列=维度。目标定义与平台开发共用，差在 owner_key 与 self 维度。"""
    columns = [ColumnOut(**col) for col in expand_columns(panel, sources)]
    layout = panel["layout"]
    editable_roles = panel.get("editable_roles") or []
    self_role = C.ROLE_PLATFORM if C.ROLE_PLATFORM in (panel.get("roles") or []) else C.ROLE_PROJECT
    self_dim = C.DIM_PLATFORM if self_role == C.ROLE_PLATFORM else C.DIM_PROJECT
    row_columns = panel.get("row_columns") or []

    # 体系常量行（主观/客观指标）挂在 __system__ 名下，与平台无关
    is_system = panel["module_key"] in C.SYSTEM_MODULES.values()
    if is_system:
        owner_key = C.SYSTEM_OWNER_KEY

    rows = _load_rows(session, owner_key, panel["module_key"])
    fields = _panel_fields(session, panel["module_key"], is_system)
    values = _load_values(session, rev.id, [r.id for r in rows])

    column_by_dim = {c.dim_key: c for c in columns}
    for col in row_columns:
        column_by_dim.setdefault(col["dim_key"], None)

    row_outs: list[RowOut] = []
    for row in rows:
        attrs = row.attrs or {}
        direction = attrs.get("direction") or _field_direction(fields) or "max"
        out = RowOut(
            row_id=row.id,
            row_key=row.row_key,
            name=attrs.get("_name") or row.row_key,
            section_key=row.section_key,
            unit=attrs.get("unit"),
            direction=direction,
            sort_no=row.sort_no,
            attrs={k: v for k, v in attrs.items() if not k.startswith("_")},
        )
        row_values = values.get(row.id, {})
        for (field_key, dim_key), value in row_values.items():
            if dim_key not in column_by_dim:
                continue
            out.values[f"{field_key}|{dim_key}"] = _cell_out(value)

        if panel.get("judge") and layout == C.LAYOUT_METRIC_BY_DIM:
            self_vals = [
                _vd_value(v) for (fk, dk), v in row_values.items() if fk == C.FIELD_TARGET and dk == self_dim
            ]
            core_dims = {c.dim_key for c in columns if c.role == C.ROLE_CORE}
            core_vals = [
                _vd_value(v) for (fk, dk), v in row_values.items() if fk == C.FIELD_TARGET and dk in core_dims
            ]
            if panel["judge"] == C.JUDGE_LACU:
                code = vd.lacu(self_vals, core_vals)
                if code:
                    out.verdict = code
                    out.verdict_basis = {"kind": "lacu", "code": code}
            else:
                code = vd.competitiveness(self_vals, core_vals, direction)
                if code:
                    out.verdict = code
                    out.verdict_basis = {
                        "kind": "competitiveness",
                        "direction": direction,
                        "project": _best(self_vals, direction),
                        "core": _best(core_vals, direction),
                    }
        row_outs.append(out)

    return PanelOut(
        key=panel["key"],
        label=panel["label"],
        layout=layout,
        module_key=panel["module_key"],
        editable=bool(editable_roles),
        columns=columns,
        fields=fields,
        rows=row_outs,
        row_columns=row_columns,
        hint=panel.get("hint"),
    )


def _best(values: list[vd.Value], direction: str) -> float | None:
    reps = [r for r in (vd.representative(v, direction) for v in values) if r is not None]
    if not reps:
        return None
    return float(min(reps) if direction == "min" else max(reps))


def _field_direction(fields: list[FieldOut]) -> str | None:
    for field in fields:
        if field.direction:
            return field.direction
    return None


def _load_rows(session: Session, owner_key: str, module_key: str) -> list[StructureRow]:
    return list(
        session.execute(
            select(StructureRow)
            .where(
                StructureRow.owner_key == owner_key,
                StructureRow.module_key == module_key,
                StructureRow.is_active.is_(True),
            )
            .order_by(StructureRow.sort_no)
        ).scalars()
    )


def _panel_fields(session: Session, module_key: str, is_system: bool) -> list[FieldOut]:
    if is_system:
        # 体系常量行只有一个可填值；单位/方向挂在行上
        return [FieldOut(field_key=C.FIELD_TARGET, label="目标值", sort_no=0, direction=None)]
    rows = session.execute(
        select(StructureField)
        .where(StructureField.module_key == module_key, StructureField.is_active.is_(True))
        .order_by(StructureField.sort_no)
    ).scalars()
    return [
        FieldOut(
            field_key=f.field_key,
            label=f.display_label,
            unit=f.display_unit,
            value_type=f.value_type,
            direction=f.direction,
            sort_no=f.sort_no,
            source=f.source,
        )
        for f in rows
    ]


def _load_values(session: Session, revision_id: str, row_ids: list[str]) -> dict[str, dict[tuple[str, str], MetricValue]]:
    if not row_ids:
        return {}
    result: dict[str, dict[tuple[str, str], MetricValue]] = {}
    for value in session.execute(
        select(MetricValue).where(
            MetricValue.revision_id == revision_id, MetricValue.row_id.in_(row_ids)
        )
    ).scalars():
        result.setdefault(value.row_id, {})[(value.field_key, value.dim_key)] = value
    return result


def _load_sources(session: Session, revision_id: str, sub_project_id: str | None = None) -> list[dict]:
    """按版本取车型来源。sub_project_id 传 None = 平台级来源（平台开发 8 个页面共用）。"""
    scope_cond = (
        VehicleSource.sub_project_id.is_(None)
        if sub_project_id is None
        else VehicleSource.sub_project_id == sub_project_id
    )
    rows = list(
        session.execute(
            select(VehicleSource)
            .where(VehicleSource.revision_id == revision_id, scope_cond)
            .order_by(VehicleSource.role, VehicleSource.seq)
        ).scalars()
    )
    vehicles = {
        v.id: v
        for v in session.execute(
            select(VehicleRef).where(VehicleRef.id.in_([r.vehicle_id for r in rows if r.vehicle_id]))
        ).scalars()
    } if any(r.vehicle_id for r in rows) else {}

    result = []
    for row in rows:
        vehicle = vehicles.get(row.vehicle_id) if row.vehicle_id else None
        result.append(
            {
                "source_id": row.id,
                "role": row.role,
                "seq": row.seq,
                "vehicle_id": row.vehicle_id,
                "label": _short_name(vehicle.full_name) if vehicle else None,
                "full_name": vehicle.full_name if vehicle else None,
                "attachment_id": row.attachment_id,
            }
        )
    return result


def _short_name(full_name: str) -> str:
    """展示去掉 4 位年份及之后的部分；下拉仍用全名区分同车型不同年款。"""
    parts = full_name.split("-")
    if len(parts) >= 3 and parts[2].isdigit():
        return "-".join(parts[:2])
    return full_name


def _sources_payload(sources: list[dict]) -> dict:
    grouped: dict[str, list[dict]] = {}
    for src in sources:
        grouped.setdefault(src["role"], []).append(src)
    for items in grouped.values():
        items.sort(key=lambda s: s["seq"])
    return grouped


def _project_derived(session: Session, sub: SubProject, ref_revision_id: str | None) -> dict:
    """本项目列的只读派生值：来自开发策划，页面只展示不回写。"""
    if not ref_revision_id:
        return {}
    param = session.execute(
        select(VehicleParam).where(
            VehicleParam.revision_id == ref_revision_id, VehicleParam.sub_project_id == sub.id
        )
    ).scalar_one_or_none()
    profile = session.execute(
        select(SubProjectProfile).where(
            SubProjectProfile.revision_id == ref_revision_id, SubProjectProfile.sub_project_id == sub.id
        )
    ).scalar_one_or_none()
    if param is None:
        return {}
    return {
        "wheelbase_mm": float(param.wheelbase_mm) if param.wheelbase_mm is not None else None,
        "track_width_text": param.track_width_text,
        "front_axle_load_half_kg": float(param.front_axle_load_half_kg) if param.front_axle_load_half_kg else None,
        "rear_axle_load_half_kg": float(param.rear_axle_load_half_kg) if param.rear_axle_load_half_kg else None,
        "design_mass_half_kg": float(param.design_mass_half_kg) if param.design_mass_half_kg else None,
        "front_axle_ratio_pct": float(param.front_axle_ratio_pct) if param.front_axle_ratio_pct else None,
        "cg_height_mm": float(param.cg_height_mm) if param.cg_height_mm else None,
        "cg_y_mm": float(param.cg_y_mm) if param.cg_y_mm else None,
        "front_scheme_id": profile.front_scheme_id if profile else None,
        "rear_scheme_id": profile.rear_scheme_id if profile else None,
    }


def _load_notes(session: Session, revision_id: str, page_key: str) -> list[dict]:
    rows = session.execute(
        select(PageNote).where(PageNote.revision_id == revision_id, PageNote.page_key == page_key)
    ).scalars()
    return [
        {
            "id": n.id,
            "note_type": n.note_type,
            "panel_key": n.panel_key,
            "row_id": n.row_id,
            "content": n.content,
            "attachment_id": n.attachment_id,
        }
        for n in rows
    ]


# ------------------------------------------------------------------ 写
def write_cells(session: Session, revision_id: str, scope_type: str, items: list[CellIn]) -> int:
    row_ids = {i.row_id for i in items}
    valid_rows = set(
        session.execute(select(StructureRow.id).where(StructureRow.id.in_(row_ids))).scalars()
    )
    missing = row_ids - valid_rows
    if missing:
        raise ValueError(f"结构行不存在: {sorted(missing)[:3]}")

    for item in items:
        value = session.execute(
            select(MetricValue).where(
                MetricValue.revision_id == revision_id,
                MetricValue.row_id == item.row_id,
                MetricValue.field_key == item.field_key,
                MetricValue.dim_key == item.dim_key,
            )
        ).scalar_one_or_none()
        if value is None:
            value = MetricValue(
                id=new_id(),
                revision_id=revision_id,
                scope_type=scope_type,
                row_id=item.row_id,
                field_key=item.field_key,
                dim_key=item.dim_key,
            )
            session.add(value)
        value.value_form = item.value_form
        value.num_min = _dec(item.num_min)
        value.num_max = _dec(item.num_max)
        value.text_value = item.text_value
    session.flush()
    return len(items)


def put_sources(session: Session, revision_id: str, sub_project_id: str | None, sources: list[SourceIn]) -> None:
    """整体替换车型来源。列是视图常量算出来的，删一台车不会留空列。"""
    scope_cond = (
        VehicleSource.sub_project_id.is_(None)
        if sub_project_id is None
        else VehicleSource.sub_project_id == sub_project_id
    )
    for row in session.execute(
        select(VehicleSource).where(VehicleSource.revision_id == revision_id, scope_cond)
    ).scalars():
        session.delete(row)
    session.flush()

    seen: set[tuple[str, int]] = set()
    for src in sources:
        key = (src.role, src.seq)
        if key in seen:
            raise ValueError(f"车型来源重复: {src.role}#{src.seq}")
        seen.add(key)
        session.add(
            VehicleSource(
                id=new_id(),
                revision_id=revision_id,
                sub_project_id=sub_project_id,
                role=src.role,
                seq=src.seq,
                vehicle_id=src.vehicle_id,
                attachment_id=src.attachment_id,
            )
        )
    session.flush()


def apply_bds(
    session: Session,
    revision_id: str,
    sub_project_id: str,
    cg_height_mm: float | None,
    driving_style: str | None,
) -> dict:
    """BDS 衍生指标：写进体系常量行的 target 字段、project 维度。"""
    computed = vd.bds_metrics(cg_height_mm, driving_style)
    if not computed:
        return {"updated": 0, "preview": {}}

    rows = {
        row.row_key: row
        for row in session.execute(
            select(StructureRow).where(
                StructureRow.owner_key == C.SYSTEM_OWNER_KEY,
                StructureRow.module_key == C.SYSTEM_MODULES[C.PANEL_HANDLING],
                StructureRow.row_key.in_(list(computed.keys())),
            )
        ).scalars()
    }

    updated = 0
    for code, payload in computed.items():
        row = rows.get(code)
        if row is None:
            continue
        value = session.execute(
            select(MetricValue).where(
                MetricValue.revision_id == revision_id,
                MetricValue.row_id == row.id,
                MetricValue.field_key == C.FIELD_TARGET,
                MetricValue.dim_key == C.DIM_PROJECT,
            )
        ).scalar_one_or_none()
        if value is None:
            value = MetricValue(
                id=new_id(),
                revision_id=revision_id,
                scope_type=C.SCOPE_SUB_TARGET,
                row_id=row.id,
                field_key=C.FIELD_TARGET,
                dim_key=C.DIM_PROJECT,
            )
            session.add(value)
        value.value_form = payload["value_form"]
        value.num_min = _dec(payload["num_min"])
        value.num_max = _dec(payload["num_max"])
        value.text_value = payload["text_value"]
        updated += 1
    session.flush()
    return {"updated": updated, "preview": computed}


def pin_reference(session: Session, revision_id: str, ref_revision_id: str | None) -> RevisionRefPin | None:
    """钉住上游开发策划的某一版；传 None 表示取消钉住，回到「跟随最新已发布」。

    只允许钉开发策划（scope=project）的已发布版本：草稿还在变，钉它等于钉了个
    随时会被改写的快照，需求里"引用"指的就是归档版。
    """
    pin = session.get(RevisionRefPin, revision_id)
    if ref_revision_id is None:
        if pin is not None:
            session.delete(pin)
            session.flush()
        return None

    ref = session.get(Revision, ref_revision_id)
    if ref is None:
        raise LookupError("引用版本不存在")
    if ref.scope_type != C.SCOPE_PROJECT:
        raise ValueError("只能引用开发策划（项目级）版本")
    if ref.status == C.REV_DRAFT:
        raise ValueError("不能引用未发布的草稿版本")

    if pin is None:
        pin = RevisionRefPin(
            revision_id=revision_id,
            ref_scope_type=ref.scope_type,
            ref_scope_id=ref.scope_id,
            ref_revision_id=ref.id,
        )
        session.add(pin)
    else:
        pin.ref_scope_type = ref.scope_type
        pin.ref_scope_id = ref.scope_id
        pin.ref_revision_id = ref.id
    session.flush()
    return pin


def driving_style_of(session: Session, project_id: str, revision_id: str | None) -> str | None:
    if not revision_id:
        return None
    profile = session.execute(
        select(ProjectProfile).where(
            ProjectProfile.revision_id == revision_id, ProjectProfile.project_id == project_id
        )
    ).scalar_one_or_none()
    return profile.driving_style if profile else None

# ================================================================== 平台开发
# 平台下 8 个页面共用一条平台版本轨（scope=platform, scope_id=platform.id）。
# 值仍然落在 metric_value / vehicle_source / page_form_value 三张通用表里，
# 没有因为多出 8 个页面就多出 8 张表。

def build_platform_page(
    session: Session,
    page_key: str,
    platform_id: str,
    revision: str | None = None,
) -> PageView:
    view = get_view(page_key)
    platform = session.get(Platform, platform_id)
    if platform is None:
        raise LookupError("平台不存在")

    rev = vs.resolve_revision(session, C.SCOPE_PLATFORM, platform_id, revision or "current")
    if rev is None:
        rev = vs.require_draft(session, C.SCOPE_PLATFORM, platform_id, "current")

    sources = _load_sources(session, rev.id, None)
    form_values = _load_form_values(session, rev.id)

    panels: list[PanelOut] = []
    for panel in view["panels"]:
        layout = panel["layout"]
        if layout in (C.LAYOUT_METRIC_BY_DIM, C.LAYOUT_FIELD_BY_DIM):
            panels.append(_build_value_panel(session, panel, platform.id, rev, sources))
        elif layout == C.LAYOUT_SOURCES:
            panels.append(
                PanelOut(
                    key=panel["key"],
                    label=panel["label"],
                    layout=layout,
                    editable=True,
                    columns=[ColumnOut(**col) for col in expand_columns(panel, sources)],
                    hint=panel.get("hint"),
                )
            )
        elif layout == C.LAYOUT_FORM:
            defaults = None
            if view["page_key"] in (C.PAGE_SIM_BASIC_KEY, C.PAGE_SIM_EXT_KEY):
                section_key = panel.get("section_key") or ""
                auto = _auto_scheme_text(session, platform_id, view["page_key"], section_key)
                if auto:
                    defaults = {"scheme": auto}
            panels.append(_form_panel_out(panel, view["page_key"], form_values, defaults))
        elif layout == C.LAYOUT_VEHICLE_COMPARE:
            panels.append(_vehicle_compare_panel(session, panel, platform, rev, sources, form_values))
        elif layout == C.LAYOUT_DOCS:
            panels.append(_docs_panel(session, panel, platform))
        else:
            panels.append(
                PanelOut(
                    key=panel["key"],
                    label=panel["label"],
                    layout=layout,
                    editable=False,
                    hint=panel.get("hint"),
                )
            )

    return PageView(
        page_key=view["page_key"],
        title=view["title"],
        revision=revision_out(rev, editable=True),
        platform={"id": platform.id, "code": platform.code, "name": platform.name},
        sources=_sources_payload(sources),
        panels=panels,
        notes=_load_notes(session, rev.id, page_key),
    )


def _form_panel_out(
    panel: dict,
    page_key: str,
    form_values: dict[tuple[str, str, str], str],
    defaults: dict[str, str] | None = None,
) -> PanelOut:
    section = panel.get("section_key") or ""
    values = {}
    for field in panel["form_fields"]:
        stored = form_values.get((page_key, section, field["field_key"]))
        # 没存过又属于"自动生成"的字段，用平台结构算出来的文本兜底
        if stored in (None, "") and defaults:
            stored = defaults.get(field["field_key"])
        values[field["field_key"]] = stored
    return PanelOut(
        key=panel["key"],
        label=panel["label"],
        layout=C.LAYOUT_FORM,
        editable=True,
        meta={
            "section_key": section,
            "fields": panel["form_fields"],
            "values": values,
        },
        hint=panel.get("hint"),
    )


def _scheme_label(session: Session, platform_id: str, category: str) -> str | None:
    scheme = session.execute(
        select(PlatformScheme).where(
            PlatformScheme.platform_id == platform_id,
            PlatformScheme.category == category,
            PlatformScheme.domain == "suspension",
        )
    ).scalars().first()
    return scheme.scheme_name if scheme else None


def _auto_scheme_text(session: Session, platform_id: str, page_key: str, section_key: str) -> str | None:
    """仿真方案由平台结构自动生成：悬架方案 + 部件行，不是让人手抄。"""
    front = _scheme_label(session, platform_id, "前悬架")
    rear = _scheme_label(session, platform_id, "后悬架")
    if not front and not rear:
        return None
    basis = "；".join(x for x in (f"前悬架 {front}" if front else "", f"后悬架 {rear}" if rear else "") if x)

    if "kc" in section_key or "modal" in section_key:
        if "modal" in section_key:
            return f"依据 {basis}，生成整车一阶扭转/弯曲与前后悬架模态工况；结果按标准格式导入。"
        return (
            f"依据 {basis}，生成 K&C 工况：平行轮跳 ±50mm、反向轮跳 ±50mm、"
            "侧向力 ±6kN、纵向力 ±6kN、回正力矩 ±50N·m；目标值从平台目标自动引入。"
        )
    # 拓展性能：把相关部件行拼进来，让人知道这次仿真覆盖哪些件
    module_map = {
        "spring": "spring",
        "stabilizer": "stabilizer",
        "tire": "tire",
        "damper": "damper",
        "handling": None,
        "comfort": None,
    }
    module_key = next((m for k, m in module_map.items() if k in section_key), None)
    if module_key:
        names = [
            str((r.attrs or {}).get("_name") or r.row_key)
            for r in _load_rows(session, platform_id, module_key)
        ]
        if names:
            return f"依据 {basis} 与{module_key}配置生成：" + "、".join(names)
    return f"依据 {basis} 生成；具体车型按平台方案勾选。"


_PLATFORM_VEHICLE_KEYS = {
    "wheelbase": "wheelbase",
    "track_front": "track_front",
    "front_overhang": "front_overhang",
    "rear_overhang": "rear_overhang",
    "front_axle_load": "front_axle_load",
    "rear_axle_load": "rear_axle_load",
    "curb_mass": "curb_mass",
    "front_axle_ratio": "front_axle_ratio",
    "cg_height": "cg_height",
}


def _vehicle_compare_panel(
    session: Session,
    panel: dict,
    platform: Platform,
    rev: Revision,
    sources: list[dict],
    form_values: dict[tuple[str, str, str], str],
) -> PanelOut:
    """车辆基本信息：平台方案列手填，竞品列取车型库，最后给一列优劣势。"""
    columns = [ColumnOut(**col) for col in expand_columns(panel, sources)]
    metrics = panel["compare_metrics"]

    vehicle_ids = [s["vehicle_id"] for s in sources if s.get("vehicle_id")]
    vehicles = {
        v.id: v
        for v in session.execute(select(VehicleRef).where(VehicleRef.id.in_(vehicle_ids))).scalars()
    } if vehicle_ids else {}

    def vehicle_num(vehicle_id: str | None, key: str) -> float | None:
        vehicle = vehicles.get(vehicle_id) if vehicle_id else None
        if vehicle is None or not vehicle.raw:
            return None
        params = vehicle.raw.get("params") or {}
        value = params.get(_PLATFORM_VEHICLE_KEYS.get(key, key))
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    values: dict[str, float] = {}
    for metric in metrics:
        key = metric["key"]
        platform_value = form_values.get(("platform-target", "vehicle_basic", key))
        try:
            values[f"{key}|{C.DIM_PLATFORM}"] = float(platform_value) if platform_value not in (None, "") else None
        except (TypeError, ValueError):
            values[f"{key}|{C.DIM_PLATFORM}"] = None
        for src in sources:
            dim = f"{C.DIM_VEHICLE_PREFIX}{src['vehicle_id'] or src['source_id']}"
            values[f"{key}|{dim}"] = vehicle_num(src.get("vehicle_id"), key)

    advantage: dict[str, dict] = {}
    for metric in metrics:
        key = metric["key"]
        mine = values.get(f"{key}|{C.DIM_PLATFORM}")
        rivals = [
            values.get(f"{key}|{C.DIM_VEHICLE_PREFIX}{s['vehicle_id'] or s['source_id']}")
            for s in sources
            if s["role"] in (C.ROLE_CORE, C.ROLE_BASE, C.ROLE_MARKET)
        ]
        rivals = [r for r in rivals if r is not None]
        if mine is None or not rivals:
            advantage[key] = {"code": None, "note": "—"}
            continue
        if metric.get("better") == "balance":
            best = min(rivals, key=lambda r: abs(r - 50.0))
            diff = abs(mine - 50.0) - abs(best - 50.0)
            advantage[key] = {
                "code": "better" if diff < -1 else ("worse" if diff > 1 else "even"),
                "note": f"距 50% 差 {abs(mine - 50.0):.1f}pt",
            }
        elif metric.get("better") == "min":
            best = min(rivals)
            advantage[key] = {
                "code": "better" if mine < best else ("worse" if mine > best else "even"),
                "note": f"最优 {best:g}",
            }
        else:
            advantage[key] = {"code": None, "note": "—"}

    return PanelOut(
        key=panel["key"],
        label=panel["label"],
        layout=C.LAYOUT_VEHICLE_COMPARE,
        editable=True,
        columns=columns,
        meta={
            "metrics": metrics,
            "values": values,
            "advantage": advantage,
            "platform_dim": C.DIM_PLATFORM,
            "form_section": "vehicle_basic",
        },
        hint=panel.get("hint"),
    )


def _docs_panel(session: Session, panel: dict, platform: Platform) -> PanelOut:
    """体系文件：只报「有没有按最新版本生成」，文件本身按需导出，不落库。"""
    published = vs.latest_published(session, C.SCOPE_PLATFORM, platform.id)
    items = []
    for item in panel["doc_items"]:
        items.append(
            {
                "code": item["code"],
                "label": item["label"],
                "source_page": item["source_page"],
                "status": "ready" if published else "missing",
                "version": f"V{published.rev_no}" if published else None,
                "generated_at": published.published_at.isoformat() if published and published.published_at else None,
            }
        )
    return PanelOut(
        key=panel["key"],
        label=panel["label"],
        layout=C.LAYOUT_DOCS,
        editable=False,
        meta={"items": items, "version": f"V{published.rev_no}" if published else None},
    )


def _load_form_values(session: Session, revision_id: str) -> dict[tuple[str, str, str], str]:
    rows = session.execute(
        select(PageFormValue).where(PageFormValue.revision_id == revision_id)
    ).scalars()
    return {(row.page_key, row.section_key, row.field_key): row.value_text for row in rows}


def write_form(session: Session, revision_id: str, items, actor_id: str | None = None) -> int:
    """表单值 upsert：一行一格，写空就置空，不删行（保留"填过又清空"的痕迹）。"""
    written = 0
    for item in items:
        row = session.execute(
            select(PageFormValue).where(
                PageFormValue.revision_id == revision_id,
                PageFormValue.page_key == item.page_key,
                PageFormValue.section_key == (item.section_key or ""),
                PageFormValue.field_key == item.field_key,
            )
        ).scalar_one_or_none()
        if row is None:
            row = PageFormValue(
                id=new_id(),
                revision_id=revision_id,
                page_key=item.page_key,
                section_key=item.section_key or "",
                field_key=item.field_key,
            )
            session.add(row)
        row.value_text = item.value_text
        row.updated_by = actor_id
        written += 1
    session.flush()
    return written


def compose_platform_scheme(session: Session, platform_id: str) -> str:
    """平台方案 = 悬架方案 + 动力总成方案 的组合文本。

    真接外部接口时这里换成"读接口返回的方案描述"；调用方（API）不变。
    """
    schemes = list(
        session.execute(
            select(PlatformScheme).where(PlatformScheme.platform_id == platform_id).order_by(PlatformScheme.sort_no)
        ).scalars()
    )
    if not schemes:
        return ""
    suspension = [
        f"{s.category} {s.scheme_name}" + (f"（轮距 {s.track_width_text}）" if s.track_width_text else "")
        for s in schemes
        if s.domain == "suspension"
    ]
    powertrain = [f"{s.category} {s.scheme_name}" for s in schemes if s.domain == "powertrain"]
    parts = []
    if suspension:
        parts.append("悬架：" + "；".join(suspension))
    if powertrain:
        parts.append("动力总成：" + "；".join(powertrain))
    return "\n".join(parts)


def build_dashboard(session: Session) -> list[dict]:
    """车型看板：一行一个子项目，字段全部从已有数据派生，不单独维护一张汇总表。"""
    rows: list[dict] = []
    for sub in session.execute(select(SubProject).order_by(SubProject.seq)).scalars():
        project = session.get(Project, sub.project_id)
        if project is None:
            continue
        project_rev = vs.get_draft(session, C.SCOPE_PROJECT, project.id) or vs.latest_published(
            session, C.SCOPE_PROJECT, project.id
        )
        param = (
            session.execute(
                select(VehicleParam).where(
                    VehicleParam.revision_id == project_rev.id, VehicleParam.sub_project_id == sub.id
                )
            ).scalar_one_or_none()
            if project_rev
            else None
        )
        profile = (
            session.execute(
                select(ProjectProfile).where(ProjectProfile.revision_id == project_rev.id)
            ).scalar_one_or_none()
            if project_rev
            else None
        )
        platform = session.get(Platform, sub.platform_id) if sub.platform_id else None
        sub_profile = (
            session.execute(
                select(SubProjectProfile).where(
                    SubProjectProfile.revision_id == project_rev.id, SubProjectProfile.sub_project_id == sub.id
                )
            ).scalar_one_or_none()
            if project_rev
            else None
        )
        published_platform = (
            vs.latest_published(session, C.SCOPE_PLATFORM, platform.id) if platform else None
        )
        # 悬架方案：把 scheme id 翻成「前：单球头麦弗逊 / 后：上单下双球头双横臂」
        suspension = ""
        if sub_profile is not None:
            front = session.get(PlatformScheme, sub_profile.front_scheme_id) if sub_profile.front_scheme_id else None
            rear = session.get(PlatformScheme, sub_profile.rear_scheme_id) if sub_profile.rear_scheme_id else None
            bits: list[str] = []
            if front is not None:
                bits.append(f"前：{front.scheme_name}")
            if rear is not None:
                bits.append(f"后：{rear.scheme_name}")
            suspension = " / ".join(bits)
        # 部件配置：引用平台结构行，按 module_key 归类成一句人话
        part_text: dict[str, str] = {}
        if project_rev is not None:
            choices = list(
                session.execute(
                    select(VehiclePartChoice)
                    .where(
                        VehiclePartChoice.revision_id == project_rev.id,
                        VehiclePartChoice.sub_project_id == sub.id,
                    )
                    .order_by(VehiclePartChoice.module_key, VehiclePartChoice.seq)
                ).scalars()
            )
            if choices:
                row_map = {
                    r.id: r
                    for r in session.execute(
                        select(StructureRow).where(StructureRow.id.in_([c.row_id for c in choices]))
                    ).scalars()
                }
                for choice in choices:
                    row = row_map.get(choice.row_id)
                    if row is None:
                        continue
                    name = (row.attrs or {}).get("_name") or row.row_key
                    part_text.setdefault(choice.module_key, "")
                    part_text[choice.module_key] += ("、" if part_text[choice.module_key] else "") + str(name)
        brand_name = profile.brand_code if profile else None
        if profile and profile.brand_code:
            brand = session.execute(
                select(Brand).where(Brand.code == profile.brand_code)
            ).scalar_one_or_none()
            if brand is not None:
                brand_name = brand.name
        milestones = {}
        if project_rev:
            plan = session.execute(
                select(MilestonePlan).where(
                    MilestonePlan.revision_id == project_rev.id, MilestonePlan.sub_project_id == sub.id
                )
            ).scalar_one_or_none()
            if plan:
                milestones = {
                    m.node_code: m.date_value.isoformat() if m.date_value else None
                    for m in session.execute(
                        select(MilestoneItem).where(MilestoneItem.plan_id == plan.id)
                    ).scalars()
                }
        rows.append(
            {
                "project_id": project.id,
                "project_code": project.code,
                "project_name": project.name,
                "sub_project_id": sub.id,
                "sub_project_name": sub.name,
                "platform_id": platform.id if platform else None,
                "platform_name": platform.name if platform else None,
                "perf_manager": profile.perf_manager if profile else None,
                "brand": brand_name,
                "sales_region": profile.sales_region if profile else None,
                "drive_type": param.drive_type if param else None,
                "energy_type": param.energy_type if param else None,
                "steering_type": param.steering_type if param else None,
                "rear_steer_type": param.rear_steer_type if param else None,
                "suspension": suspension or None,
                "damper_config": part_text.get("damper") or None,
                "spring_config": part_text.get("spring") or None,
                "tire_config": part_text.get("tire") or None,
                "front_scheme_id": sub_profile.front_scheme_id if sub_profile else None,
                "rear_scheme_id": sub_profile.rear_scheme_id if sub_profile else None,
                "milestones": milestones,
                "platform_docs_version": f"V{published_platform.rev_no}" if published_platform else None,
                "doc_warning": published_platform is None,
            }
        )
    return rows
