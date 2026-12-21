"""结构同步：外部 JSON → 模块 + 行 + 字段（v2 不再存快照整包）。

关键约束：
- 同步只覆盖 auto_label / auto_unit，本地覆盖（label_override / unit_override）不动；
- 本地补录字段只存在本地（auto_label 为空），同步不会清掉它；
- 悬架方案 / 动力总成方案 / 减振器类型 一律从 structure_row 派生，不另外建表；
- 新增平台、新增方案、新增减振器类型、新增衬套/硬点行，一律不需要改代码或加表。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import Platform, StructureField, StructureModule, StructureRow, new_id
from app.module_catalog import (
    MODULE_LABELS,
    MODULE_NAME_FIELDS,
    MODULE_ROW_FIELDS,
    derive_field_keys,
    row_name,
)


def sync_platform_structure(session: Session, platform_id: str, data: dict) -> dict:
    platform = session.get(Platform, platform_id)
    if platform is None:
        raise LookupError("平台不存在")

    schema_version = str(data.get("schemaVersion") or "1.0")
    detail = _pick_detail(data, platform)
    modules = (detail or {}).get("modules") or {}

    rows_written = 0
    module_index = 0
    for module_key, module in modules.items():
        module_index += 1
        upsert_module(
            session,
            owner_key=platform_id,
            platform_id=platform_id,
            module_key=module_key,
            module_name=MODULE_LABELS.get(module_key, module_key),
            columns=[
                {"key": key, "label": label, "unit": unit}
                for key, label, unit in _catalog_fields(data, module_key)
            ],
            section_fields=list(MODULE_ROW_FIELDS.get(module_key, [])),
            sort_no=module_index,
        )

        row_fields = MODULE_ROW_FIELDS.get(module_key)
        for row in module.get("rows") or []:
            if not isinstance(row, dict):
                continue
            fields = row_fields or sorted(row.keys())
            row_key = "|".join(str(row.get(f, "")) for f in fields)
            section_key = str(row.get("section") or row.get("category") or "")
            existing = session.execute(
                select(StructureRow).where(
                    StructureRow.owner_key == platform_id,
                    StructureRow.module_key == module_key,
                    StructureRow.section_key == section_key,
                    StructureRow.row_key == row_key,
                )
            ).scalar_one_or_none()
            attrs = dict(row)
            attrs.setdefault("_name", row_name(module_key, row, row_key))
            if existing is None:
                session.add(
                    StructureRow(
                        id=new_id(),
                        owner_key=platform_id,
                        catalog_source=C.CATALOG_PLATFORM,
                        platform_id=platform_id,
                        module_key=module_key,
                        section_key=section_key,
                        row_key=row_key,
                        attrs=attrs,
                        catalog_version=schema_version,
                        sort_no=rows_written,
                    )
                )
            else:
                existing.attrs = attrs
                existing.catalog_version = schema_version
                existing.is_active = True
            rows_written += 1

        # 字段：优先用 moduleCatalog，没有就从行数据反推
        for field_key, label, unit in _catalog_fields(data, module_key):
            _upsert_field(session, platform_id, module_key, field_key, label or field_key, unit)
        for row in module.get("rows") or []:
            if isinstance(row, dict):
                for field_key, label, unit in derive_field_keys(module_key, row):
                    _upsert_field(session, platform_id, module_key, field_key, label or field_key, unit)

    session.flush()
    return {
        "schema_version": schema_version,
        "modules": len(modules),
        "rows": rows_written,
    }


def upsert_module(
    session: Session,
    owner_key: str,
    platform_id: str | None,
    module_key: str,
    module_name: str | None = None,
    columns: list | None = None,
    section_fields: list | None = None,
    group_keys: list | None = None,
    meta: dict | None = None,
    sort_no: int = 0,
) -> StructureModule:
    module = session.execute(
        select(StructureModule).where(
            StructureModule.owner_key == owner_key, StructureModule.module_key == module_key
        )
    ).scalar_one_or_none()
    if module is None:
        module = StructureModule(
            id=new_id(),
            owner_key=owner_key,
            platform_id=platform_id,
            module_key=module_key,
            sort_no=sort_no,
        )
        session.add(module)
        session.flush()
    module.module_name = module_name or module.module_name or MODULE_LABELS.get(module_key, module_key)
    if columns is not None:
        module.columns = columns
    if section_fields is not None:
        module.section_fields = section_fields
    if group_keys is not None:
        module.group_keys = group_keys
    if meta is not None:
        module.meta = meta
    module.sort_no = sort_no
    return module


def _pick_detail(data: dict, platform: Platform) -> dict | None:
    details = data.get("platformDetails") or {}
    if platform.external_platform_id is not None:
        detail = details.get(str(platform.external_platform_id))
        if detail:
            return detail
    if len(details) == 1:
        return next(iter(details.values()))
    for _key, detail in details.items():
        if detail.get("platformName") == platform.name:
            return detail
    return None


def _catalog_fields(data: dict, module_key: str):
    catalog = data.get("moduleCatalog")
    if not catalog:
        return []
    entries = catalog.items() if isinstance(catalog, dict) else []
    if isinstance(catalog, list):
        entries = [(m.get("moduleKey") or m.get("module_key"), m) for m in catalog if isinstance(m, dict)]

    for key, spec in entries:
        if key != module_key or not isinstance(spec, dict):
            continue
        fields = spec.get("fields") or spec.get("structureFields")
        if isinstance(fields, dict):
            items = [{"key": k, **(v if isinstance(v, dict) else {})} for k, v in fields.items()]
        elif isinstance(fields, list):
            items = [f if isinstance(f, dict) else {"key": f} for f in fields]
        else:
            items = []
        result = []
        for item in items:
            field_key = item.get("key") or item.get("fieldKey") or item.get("name")
            if not field_key:
                continue
            result.append((field_key, item.get("label") or item.get("name") or field_key, item.get("unit")))
        return result
    return []


def _upsert_field(
    session: Session,
    owner_key: str,
    module_key: str,
    field_key: str,
    label: str | None,
    unit: str | None,
    *,
    value_type: str = "number",
    direction: str | None = None,
    local: bool = False,
) -> StructureField:
    existing = session.execute(
        select(StructureField).where(
            StructureField.owner_key == owner_key,
            StructureField.module_key == module_key,
            StructureField.field_key == field_key,
        )
    ).scalar_one_or_none()
    if existing is None:
        max_sort = session.execute(
            select(func.max(StructureField.sort_no)).where(
                StructureField.owner_key == owner_key, StructureField.module_key == module_key
            )
        ).scalar_one_or_none()
        field = StructureField(
            id=new_id(),
            owner_key=owner_key,
            module_key=module_key,
            field_key=field_key,
            auto_label=None if local else label,
            auto_unit=None if local else unit,
            label_override=label if local else None,
            unit_override=unit if local else None,
            value_type=value_type,
            direction=direction,
            sort_no=(max_sort if max_sort is not None else -1) + 10,
        )
        session.add(field)
        session.flush()
        return field

    if local:
        existing.label_override = label
        if unit is not None:
            existing.unit_override = unit
        existing.value_type = value_type
        existing.direction = direction or existing.direction
        existing.is_active = True
        return existing

    # 只刷新接口基线，本地覆盖值保持
    existing.auto_label = label or existing.auto_label
    existing.auto_unit = unit or existing.auto_unit
    existing.is_active = True
    return existing


def register_local_field(
    session: Session,
    module_key: str,
    field_key: str,
    label: str,
    unit: str | None = None,
    value_type: str = "number",
    direction: str | None = None,
    owner_key: str | None = None,
) -> StructureField:
    """本地补录字段：接口不认识（auto_label 为空），同步时不会被清掉。"""
    existing = session.execute(
        select(StructureField).where(
            StructureField.module_key == module_key, StructureField.field_key == field_key
        )
    ).scalars().first()
    if existing is not None and owner_key is None:
        existing.label_override = label
        if unit is not None:
            existing.unit_override = unit
        existing.value_type = value_type
        existing.direction = direction or existing.direction
        existing.is_active = True
        return existing
    return _upsert_field(
        session,
        owner_key or C.SYSTEM_OWNER_KEY,
        module_key,
        field_key,
        label,
        unit,
        value_type=value_type,
        direction=direction,
        local=True,
    )


def update_field_override(
    session: Session,
    module_key: str,
    field_key: str,
    *,
    label: str | None = None,
    unit: str | None = None,
    direction: str | None = None,
    is_active: bool | None = None,
    owner_key: str | None = None,
) -> StructureField:
    """改显示名/单位/方向/启停。改了就算本地覆盖，后续同步不覆盖它。"""
    stmt = select(StructureField).where(
        StructureField.module_key == module_key, StructureField.field_key == field_key
    )
    if owner_key is not None:
        stmt = stmt.where(StructureField.owner_key == owner_key)
    field = session.execute(stmt.limit(1)).scalar_one_or_none()
    if field is None:
        raise LookupError("字段不存在")
    if label is not None:
        field.label_override = label
    if unit is not None:
        field.unit_override = unit
    if direction is not None:
        field.direction = direction
    if is_active is not None:
        field.is_active = is_active
    return field


def list_fields(session: Session, module_key: str, owner_key: str | None = None) -> list[StructureField]:
    stmt = select(StructureField).where(StructureField.module_key == module_key)
    if owner_key is not None:
        stmt = stmt.where(StructureField.owner_key == owner_key)
    return list(session.execute(stmt.order_by(StructureField.sort_no, StructureField.id)).scalars())


def module_label(module_key: str) -> str:
    return MODULE_LABELS.get(module_key, module_key)


def field_category(module_key: str) -> str:
    """给前端分组用：同一个模块的字段来自同一份结构。"""
    return MODULE_LABELS.get(module_key, module_key)


# ------------------------------------------------------------------ 从结构行派生方案（不建表）
def derive_schemes(
    session: Session,
    platform_id: str,
    domain: str | None = None,
    category: str | None = None,
) -> list[dict]:
    """悬架 / 动力总成方案 = structure_row(suspension / powertrain) 的派生视图。"""
    rows = list(
        session.execute(
            select(StructureRow)
            .where(
                StructureRow.owner_key == platform_id,
                StructureRow.module_key.in_(("suspension", "powertrain")),
                StructureRow.is_active.is_(True),
            )
            .order_by(StructureRow.sort_no)
        ).scalars()
    )
    result: list[dict] = []
    for row in rows:
        attrs = row.attrs or {}
        row_domain = "suspension" if row.module_key == "suspension" else "powertrain"
        row_category = attrs.get("category") or ""
        if row_domain == "suspension":
            scheme_name = attrs.get("suspensionScheme") or ""
            scheme_type = attrs.get("suspensionType")
            track_width = attrs.get("trackWidth")
        else:
            scheme_name = attrs.get("ptName") or ""
            scheme_type = attrs.get("ptType")
            track_width = None
        if not row_category or not scheme_name:
            continue
        if domain and row_domain != domain:
            continue
        if category and row_category != category:
            continue
        result.append(
            {
                "id": row.id,
                "domain": row_domain,
                "category": row_category,
                "scheme_type": scheme_type,
                "scheme_name": scheme_name,
                "track_width_text": str(track_width) if track_width is not None and track_width != "" else None,
            }
        )
    return result


def derive_damper_types(session: Session, platform_id: str) -> list[str]:
    rows = session.execute(
        select(StructureRow)
        .where(
            StructureRow.owner_key == platform_id,
            StructureRow.module_key == "damper",
            StructureRow.is_active.is_(True),
        )
        .order_by(StructureRow.sort_no)
    ).scalars()
    names: list[str] = []
    for row in rows:
        damper_type = (row.attrs or {}).get("damperType")
        if damper_type and damper_type not in names:
            names.append(damper_type)
    return names


def platform_scheme_text(session: Session, platform_id: str) -> str:
    """平台方案 = 悬架方案 + 动力总成方案 的组合文本（派生，不落库）。"""
    schemes = derive_schemes(session, platform_id)
    if not schemes:
        return ""
    suspension = [
        f"{s['category']} {s['scheme_name']}" + (f"（轮距 {s['track_width_text']}）" if s["track_width_text"] else "")
        for s in schemes
        if s["domain"] == "suspension"
    ]
    powertrain = [f"{s['category']} {s['scheme_name']}" for s in schemes if s["domain"] == "powertrain"]
    parts = []
    if suspension:
        parts.append("悬架：" + "；".join(suspension))
    if powertrain:
        parts.append("动力总成：" + "；".join(powertrain))
    return "\n".join(parts)


__all__ = [
    "sync_platform_structure",
    "upsert_module",
    "register_local_field",
    "update_field_override",
    "list_fields",
    "module_label",
    "derive_schemes",
    "derive_damper_types",
    "platform_scheme_text",
    "MODULE_NAME_FIELDS",
]