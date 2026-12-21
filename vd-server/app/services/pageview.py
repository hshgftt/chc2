"""页面装配：视图常量 + 结构行 + 值表 → 一个可直接渲染的 payload（v2 值层）。

同一套代码服务两种面板：
- metric_by_dim：行=体系常量指标，列=维度（目标定义的主客观表）
- field_by_dim：行=平台结构实例（衬套/硬点…），列=字段×维度（平台模块）

页面换布局只改 views.py；指标增减只改结构层数据；表单内容落 form_value / form_row；
两者都不动数据库。
"""

from __future__ import annotations

import copy
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.errors import StaleVersionError
from app.models import (
    FormRow,
    FormValue,
    MetricValue,
    Note,
    Platform,
    Project,
    Revision,
    RevisionRef,
    StructureField,
    StructureRow,
    SubProject,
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
from app.services import formstore as fs
from app.services import structure as st
from app.services import verdict as vd
from app.services import versioning as vs
from app.services.planning import revision_out
from app.views import expand_columns, form_key_for, get_view


def _dec(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _cell_out(value: MetricValue) -> CellOut:
    return CellOut(
        value_form=value.value_form,
        num_min=float(value.num_min) if value.num_min is not None else None,
        num_max=float(value.num_max) if value.num_max is not None else None,
        text_value=value.text_value,
        version=value.version or 1,
        updated_by=value.updated_by,
        updated_at=value.updated_at,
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

    rev = vs.resolve_revision(session, C.SCOPE_SUB_PROJECT, sub_project_id, revision or "current")
    if rev is None:
        rev = vs.require_draft(session, C.SCOPE_SUB_PROJECT, sub_project_id, "current")

    sources = _load_sources(session, rev.id)
    ref_row = vs.find_ref(session, rev.id, C.SCOPE_PROJECT, sub.project_id) or vs.find_ref(
        session, rev.id, C.SCOPE_PROJECT
    )
    pinned = bool(ref_row is not None and ref_row.mode == vs.REF_PINNED and ref_row.ref_revision_id)
    published_project = vs.latest_published(session, C.SCOPE_PROJECT, sub.project_id)
    if ref_revision:
        effective_ref = ref_revision
    elif pinned:
        effective_ref = ref_row.ref_revision_id
    else:
        effective_ref = published_project.id if published_project else None

    stale = bool(
        not pinned
        and ref_row is not None
        and ref_row.last_seen_revision_id
        and published_project is not None
        and published_project.id != ref_row.last_seen_revision_id
    )

    panels = [
        _build_panel(session, view, panel, sub, rev, sources)
        for panel in view["panels"]
    ]

    ref_pin = None
    if effective_ref:
        ref_rev = session.get(Revision, effective_ref)
        ref_pin = {
            "revision_id": effective_ref,
            "rev_no": ref_rev.rev_no if ref_rev else None,
            "pinned": pinned,
            "stale": stale,
        }

    return PageView(
        page_key=view["page_key"],
        title=view["title"],
        revision=revision_out(rev, editable=True),
        ref_pin=ref_pin,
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
    fields = _panel_fields(session, owner_key, panel["module_key"], is_system)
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


def _panel_fields(session: Session, owner_key: str, module_key: str, is_system: bool) -> list[FieldOut]:
    if is_system:
        # 体系常量行只有一个可填值；单位/方向挂在行上
        return [FieldOut(field_key=C.FIELD_TARGET, label="目标值", sort_no=0, direction=None)]
    rows = session.execute(
        select(StructureField)
        .where(
            StructureField.owner_key == owner_key,
            StructureField.module_key == module_key,
            StructureField.is_active.is_(True),
        )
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


def _load_sources(session: Session, revision_id: str) -> list[dict]:
    """按版本取车型来源：平台级来源挂在平台 revision，子项目级挂在子项目 revision，按 revision 自然隔离。"""
    rows = list(
        session.execute(
            select(VehicleSource)
            .where(VehicleSource.revision_id == revision_id)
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
    """本项目列的只读派生值：来自开发策划（planning.vehicle_param / planning.sub_project）。"""
    if not ref_revision_id:
        return {}
    param = fs.get_form_values(session, ref_revision_id, C.DOMAIN_VEHICLE_PARAM, sub.id)
    if not param:
        return {}
    sub_profile = fs.get_form_values(session, ref_revision_id, C.DOMAIN_SUB_PROJECT, sub.id)

    def num(key: str) -> float | None:
        return fs.decode_num(param.get(key))

    return {
        "wheelbase_mm": num("wheelbase_mm"),
        "track_width_text": fs.decode_text(param.get("track_width_text")),
        "front_axle_load_half_kg": num("front_axle_load_half_kg"),
        "rear_axle_load_half_kg": num("rear_axle_load_half_kg"),
        "design_mass_half_kg": num("design_mass_half_kg"),
        "front_axle_ratio_pct": num("front_axle_ratio_pct"),
        "cg_height_mm": num("cg_height_mm"),
        "cg_y_mm": num("cg_y_mm"),
        "front_scheme_id": fs.decode_text(sub_profile.get("front_scheme_id")),
        "rear_scheme_id": fs.decode_text(sub_profile.get("rear_scheme_id")),
    }


def _load_notes(session: Session, revision_id: str, page_key: str) -> list[dict]:
    prefix = f"{page_key}."
    rows = session.execute(
        select(Note)
        .where(Note.revision_id == revision_id, Note.note_key.like(f"{prefix}%"))
        .order_by(Note.note_key, Note.row_key)
    ).scalars()
    return [
        {
            "id": n.id,
            "note_type": n.note_key[len(prefix):],
            "panel_key": None,
            "row_id": n.row_key or None,
            "content": n.content,
            "attachment_id": n.attachment_id,
        }
        for n in rows
    ]


def add_note(session: Session, revision_id: str, page_key: str, payload, actor_id: str | None = None) -> Note:
    """备注落 note 表：note_key = 页面 + 备注类型，row_key = 行 id（可空）。同键覆盖。"""
    note_key = f"{page_key}.{payload.note_type or 'summary'}"
    row_key = payload.row_id or ""
    note = session.execute(
        select(Note).where(
            Note.revision_id == revision_id, Note.note_key == note_key, Note.row_key == row_key
        )
    ).scalar_one_or_none()
    if note is None:
        note = Note(id=new_id(), revision_id=revision_id, note_key=note_key, row_key=row_key)
        session.add(note)
    else:
        note.version = (note.version or 1) + 1
    note.content = payload.content
    note.attachment_id = payload.attachment_id
    note.updated_by = actor_id
    session.flush()
    return note


# ------------------------------------------------------------------ 写
def write_cells(
    session: Session,
    revision_id: str,
    items: list[CellIn],
    actor_id: str | None = None,
    *,
    force: bool = False,
) -> int:
    """批量 upsert 值（单事务，整批成功或整批回滚）。

    乐观锁：cell 带 version 时校验当前值版本；不一致即 409 STALE_VERSION，
    conflicts 列明细（期望版本/当前版本/最后修改人/时间），整批不落库。
    不带 version 或 force=True 时按整页覆盖语义直接写。
    """
    row_ids = {i.row_id for i in items}
    valid_rows = set(
        session.execute(select(StructureRow.id).where(StructureRow.id.in_(row_ids))).scalars()
    )
    missing = row_ids - valid_rows
    if missing:
        raise ValueError(f"结构行不存在: {sorted(missing)[:3]}")

    # 第一遍：校验乐观锁版本，收集冲突；有冲突直接抛错，不写任何一格
    existing: dict[tuple[str, str, str], MetricValue] = {}
    for value in session.execute(
        select(MetricValue).where(MetricValue.revision_id == revision_id, MetricValue.row_id.in_(row_ids))
    ).scalars():
        existing[(value.row_id, value.field_key, value.dim_key)] = value

    conflicts: list[dict] = []
    if not force:
        for item in items:
            expected = getattr(item, "version", None)
            if expected is None:
                continue
            current = existing.get((item.row_id, item.field_key, item.dim_key))
            current_version = (current.version or 1) if current is not None else 0
            if current_version != expected:
                conflicts.append(
                    {
                        "row_id": item.row_id,
                        "field_key": item.field_key,
                        "dim_key": item.dim_key,
                        "expected_version": expected,
                        "current_version": current_version,
                        "updated_by": current.updated_by if current is not None else None,
                        "updated_at": current.updated_at.isoformat() if current is not None and current.updated_at else None,
                    }
                )
    if conflicts:
        raise StaleVersionError(
            f"有 {len(conflicts)} 格数据已被其他人修改，请刷新后重试", conflicts=conflicts
        )

    # 第二遍：写入
    for item in items:
        key = (item.row_id, item.field_key, item.dim_key)
        value = existing.get(key)
        if value is None:
            value = MetricValue(
                id=new_id(),
                revision_id=revision_id,
                row_id=item.row_id,
                field_key=item.field_key,
                dim_key=item.dim_key,
                version=1,
            )
            session.add(value)
            existing[key] = value
        else:
            value.version = (value.version or 1) + 1
        value.value_form = item.value_form
        value.num_min = _dec(item.num_min)
        value.num_max = _dec(item.num_max)
        value.text_value = item.text_value
        value.updated_by = actor_id
    session.flush()
    return len(items)


def put_sources(session: Session, revision_id: str, sources: list[SourceIn]) -> None:
    """整体替换车型来源（按 revision 隔离）。列是视图常量算出来的，删一台车不会留空列。"""
    for row in session.execute(
        select(VehicleSource).where(VehicleSource.revision_id == revision_id)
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
                row_id=row.id,
                field_key=C.FIELD_TARGET,
                dim_key=C.DIM_PROJECT,
            )
            session.add(value)
        else:
            value.version = (value.version or 1) + 1
        value.value_form = payload["value_form"]
        value.num_min = _dec(payload["num_min"])
        value.num_max = _dec(payload["num_max"])
        value.text_value = payload["text_value"]
        updated += 1
    session.flush()
    return {"updated": updated, "preview": computed}


def pin_reference(session: Session, revision_id: str, ref_revision_id: str | None) -> RevisionRef | None:
    """钉住上游开发策划的某一版；传 None 表示取消钉住，回到「跟随最新已发布」。

    只允许钉开发策划（scope=project）的已发布版本：草稿还在变，钉它等于钉了个
    随时会被改写的快照，需求里"引用"指的就是归档版。
    """
    existing = vs.find_ref(session, revision_id, C.SCOPE_PROJECT)
    if ref_revision_id is None:
        if existing is not None:
            if existing.ref_revision_id:
                existing.last_seen_revision_id = existing.ref_revision_id
            existing.mode = vs.REF_FOLLOW_LATEST
            existing.ref_revision_id = None
            session.flush()
        return existing

    ref = session.get(Revision, ref_revision_id)
    if ref is None:
        raise LookupError("引用版本不存在")
    if ref.scope_type != C.SCOPE_PROJECT:
        raise ValueError("只能引用开发策划（项目级）版本")
    if ref.status != C.REV_PUBLISHED:
        raise ValueError("不能引用未发布的草稿版本")

    existing = vs.find_ref(session, revision_id, C.SCOPE_PROJECT, ref.scope_id)
    if existing is None:
        existing = RevisionRef(
            id=new_id(),
            revision_id=revision_id,
            ref_scope_type=ref.scope_type,
            ref_scope_id=ref.scope_id,
        )
        session.add(existing)
    existing.ref_revision_id = ref.id
    existing.mode = vs.REF_PINNED
    existing.last_seen_revision_id = ref.id
    session.flush()
    return existing


def driving_style_of(session: Session, project_id: str, revision_id: str | None) -> str | None:
    if not revision_id:
        return None
    rows = fs.get_form_values(session, revision_id, C.DOMAIN_PROJECT_PROFILE)
    return fs.decode_text(rows.get("driving_style"))


# ================================================================== 平台开发
# 平台下 8 个页面共用一条平台版本轨（scope=platform, scope_id=platform.id）。
# 值仍然落在 metric_value / vehicle_source / form_value / note 四张通用表里，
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

    sources = _load_sources(session, rev.id)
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
    form_key = panel.get("form_key") or form_key_for(page_key, section)
    values = {}
    for field in panel["form_fields"]:
        stored = form_values.get((form_key, "", field["field_key"]))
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
            "form_key": form_key,
            "fields": panel["form_fields"],
            "values": values,
        },
        hint=panel.get("hint"),
    )


def _scheme_label(session: Session, platform_id: str, category: str) -> str | None:
    schemes = st.derive_schemes(session, platform_id, domain="suspension", category=category)
    return schemes[0]["scheme_name"] if schemes else None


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
    form_key = panel.get("form_key") or form_key_for("platform-target", "vehicle_basic")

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
        platform_value = form_values.get((form_key, "", key))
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
        select(FormValue).where(FormValue.revision_id == revision_id)
    ).scalars()
    return {(row.form_key, row.sub_key, row.field_key): row.value_text for row in rows}


def write_form(
    session: Session,
    revision_id: str,
    items,
    actor_id: str | None = None,
    *,
    force: bool = False,
) -> int:
    """表单值 upsert：入参仍是 (page_key, section_key, field_key)，这里翻译成逻辑域 form_key。

    写空就置空，不删行（保留"填过又清空"的痕迹）。
    乐观锁：item.version 非空时校验 form_value 当前版本；冲突整批回滚 409。
    """
    if not force:
        conflicts: list[dict] = []
        for item in items:
            expected = getattr(item, "version", None)
            if expected is None:
                continue
            form_key = form_key_for(item.page_key, item.section_key or "")
            row = fs.get_form_values(session, revision_id, form_key, "").get(item.field_key)
            current_version = (row.version or 1) if row is not None else 0
            if current_version != expected:
                conflicts.append(
                    {
                        "form_key": form_key,
                        "field_key": item.field_key,
                        "expected_version": expected,
                        "current_version": current_version,
                        "updated_by": row.updated_by if row is not None else None,
                        "updated_at": row.updated_at.isoformat() if row is not None and row.updated_at else None,
                    }
                )
        if conflicts:
            raise StaleVersionError(
                f"有 {len(conflicts)} 个字段已被其他人修改，请刷新后重试", conflicts=conflicts
            )

    grouped: dict[str, dict[str, str | None]] = {}
    for item in items:
        form_key = form_key_for(item.page_key, item.section_key or "")
        grouped.setdefault(form_key, {})[item.field_key] = item.value_text
    written = 0
    for form_key, values in grouped.items():
        written += fs.set_form_values(session, revision_id, form_key, "", values, actor_id)
    return written


def compose_platform_scheme(session: Session, platform_id: str) -> str:
    """平台方案 = 悬架方案 + 动力总成方案 的组合文本（从 structure_row 派生）。"""
    return st.platform_scheme_text(session, platform_id)


def _suspension_text(session: Session, platform_id: str) -> str:
    schemes = st.derive_schemes(session, platform_id, domain="suspension")
    bits: list[str] = []
    for s in schemes:
        if s["category"] == "前悬架":
            bits.insert(0, f"前：{s['scheme_name']}")
        elif s["category"] == "后悬架":
            bits.append(f"后：{s['scheme_name']}")
    return " / ".join(bits)


def build_dashboard(session: Session) -> list[dict]:
    """车型看板：一行一个子项目，字段全部从已有数据派生，不单独维护一张汇总表。"""
    rows: list[dict] = []
    for sub in session.execute(select(SubProject).order_by(SubProject.seq)).scalars():
        project = session.get(Project, sub.project_id)
        if project is None:
            continue
        project_rev = vs.get_working(session, C.SCOPE_PROJECT, project.id) or vs.latest_published(
            session, C.SCOPE_PROJECT, project.id
        )
        profile_form = (
            fs.get_form_values(session, project_rev.id, C.DOMAIN_PROJECT_PROFILE) if project_rev else {}
        )
        param_form = (
            fs.get_form_values(session, project_rev.id, C.DOMAIN_VEHICLE_PARAM, sub.id) if project_rev else {}
        )
        sub_form = (
            fs.get_form_values(session, project_rev.id, C.DOMAIN_SUB_PROJECT, sub.id) if project_rev else {}
        )
        platform = session.get(Platform, sub.platform_id) if sub.platform_id else None
        published_platform = (
            vs.latest_published(session, C.SCOPE_PLATFORM, platform.id) if platform else None
        )

        # 悬架方案：从平台结构行派生「前：单球头麦弗逊 / 后：上单下双球头双横臂」
        suspension = _suspension_text(session, platform.id) if platform else ""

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

        brand_code = fs.decode_text(profile_form.get("brand_code"))
        brand_name = C.BRAND_NAMES.get(brand_code, brand_code) if brand_code else None

        milestones: dict = {}
        if project_rev is not None:
            milestone_row = fs.get_form_row(
                session, project_rev.id, C.DOMAIN_MILESTONE, sub.id, sub.id
            )
            if milestone_row is not None:
                data = milestone_row.data or {}
                milestones = {
                    code: (entry.get("date_value") if isinstance(entry, dict) else None)
                    for code, entry in data.items()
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
                "perf_manager": fs.decode_text(profile_form.get("perf_manager")),
                "brand": brand_name,
                "sales_region": fs.decode_text(profile_form.get("sales_region")),
                "drive_type": fs.decode_text(param_form.get("drive_type")),
                "energy_type": fs.decode_text(param_form.get("energy_type")),
                "steering_type": fs.decode_text(param_form.get("steering_type")),
                "rear_steer_type": fs.decode_text(param_form.get("rear_steer_type")),
                "suspension": suspension or None,
                "damper_config": part_text.get("damper") or None,
                "spring_config": part_text.get("spring") or None,
                "tire_config": part_text.get("tire") or None,
                "front_scheme_id": fs.decode_text(sub_form.get("front_scheme_id")),
                "rear_scheme_id": fs.decode_text(sub_form.get("rear_scheme_id")),
                "milestones": milestones,
                "platform_docs_version": f"V{published_platform.rev_no}" if published_platform else None,
                "doc_warning": published_platform is None,
            }
        )
    return rows