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
    seen_rows: dict[tuple[str, str, str], StructureRow] = {}
    for module_key, module in modules.items():
        module_index += 1
        rows = module.get("rows") or []
        catalog_fields = _catalog_fields(data, module_key)
        column_fields = _column_fields(module)
        if catalog_fields:
            field_defs = [(k, label, unit, "number") for k, label, unit in catalog_fields]
            columns = [{"key": k, "label": label, "unit": unit} for k, label, unit in catalog_fields]
        elif column_fields:
            field_defs = column_fields
            columns = [{"key": k, "label": label, "unit": unit} for k, label, unit, _vt in column_fields]
        else:
            field_defs = [
                (k, label, unit, "number") for k, label, unit in derive_field_keys(module_key, rows[0] if rows else {})
            ]
            columns = [{"key": k, "label": label, "unit": unit} for k, label, unit, _vt in field_defs]
        if module.get("columns") is not None:
            columns = module["columns"]

        upsert_module(
            session,
            owner_key=platform_id,
            platform_id=platform_id,
            module_key=module_key,
            module_name=module.get("moduleName") or MODULE_LABELS.get(module_key, module_key),
            columns=columns,
            section_fields=list(module.get("sectionFields") or MODULE_ROW_FIELDS.get(module_key, [])),
            group_keys=list(module.get("groupKeys") or []),
            meta={"rowCount": len(rows), "hasColumns": bool(module.get("columns"))},
            sort_no=module_index,
        )

        row_fields = MODULE_ROW_FIELDS.get(module_key)
        raw_rows = [dict(r) for r in rows if isinstance(r, dict)]
        # 行显示名去重：同一模块里名字撞车（如前后悬架各有一个「副车架前衬套」）时，
        # 自动补一个能区分的结构字段（buschingCode / 方案名…），保证页面行名唯一。
        base_names: dict[str, list[int]] = {}
        row_meta: list[tuple[dict, list[str], str, str]] = []
        for idx, raw in enumerate(raw_rows):
            fields = row_fields or sorted(raw.keys())
            rk = "|".join(str(raw.get(f, "")) for f in fields)
            base = row_name(module_key, raw, rk)
            base_names.setdefault(base, []).append(idx)
            row_meta.append((raw, fields, rk, base))
        for _base, idxs in base_names.items():
            if len(idxs) <= 1:
                continue
            used: set[str] = set()
            for i in idxs:
                raw, fields, rk, base = row_meta[i]
                extras = [str(raw.get(f)) for f in fields if raw.get(f) not in (None, "") and str(raw.get(f)) not in base]
                suffix = extras[0] if extras else rk
                name = f"{base} · {suffix}"
                if name in used:
                    name = f"{base} · {rk}"
                used.add(name)
                row_meta[i] = (raw, fields, rk, name)

        for raw, fields, row_key, display_name in row_meta:
            row = raw
            section_key = str(row.get("section") or row.get("category") or "")
            row_ident = (module_key, section_key, row_key)
            existing = seen_rows.get(row_ident)
            if existing is None:
                existing = session.execute(
                    select(StructureRow).where(
                        StructureRow.owner_key == platform_id,
                        StructureRow.module_key == module_key,
                        StructureRow.section_key == section_key,
                        StructureRow.row_key == row_key,
                    )
                ).scalar_one_or_none()
            attrs = dict(row)
            attrs["_name"] = display_name
            if existing is None:
                existing = StructureRow(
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
                session.add(existing)
            else:
                existing.attrs = attrs
                existing.catalog_version = schema_version
                existing.is_active = True
            seen_rows[row_ident] = existing
            rows_written += 1

        # 字段：优先用 moduleCatalog，其次用模块 columns 的列定义，最后从行数据反推
        for field_key, label, unit, value_type in field_defs:
            _upsert_field(session, platform_id, module_key, field_key, label or field_key, unit, value_type=value_type)
        for row in rows:
            if isinstance(row, dict):
                for field_key, label, unit in derive_field_keys(module_key, row):
                    _upsert_field(session, platform_id, module_key, field_key, label or field_key, unit)

    # v2：本次接口没有下发的旧行停用（is_active=False），保留数据但不参与展示；
    # 本地补录字段（source=local）不受影响。
    seen_ids = {r.id for r in seen_rows.values()}
    persisted = session.execute(
        select(StructureRow).where(
            StructureRow.owner_key == platform_id,
            StructureRow.catalog_source == C.CATALOG_PLATFORM,
            StructureRow.is_active.is_(True),
        )
    ).scalars()
    for row in persisted:
        if row.id not in seen_ids:
            row.is_active = False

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


_DIRECTION_KEYS = {"x", "y", "z", "tx", "ty", "tz"}


def _column_fields(module: dict) -> list[tuple[str, str, str | None, str]]:
    """模块 columns 里声明的可填列（接口 v2.0：bushingStiffness / bushingParam / 液压衬套等）。

    只认带 key 的列对象；kc 这类「列 = 悬架方案标签」的 dict-of-strings 不算字段定义。
    方向列 X/Y/Z/TX/TY/TZ 统一小写字段名，显示名补成「X 向」。
    """
    cols = module.get("columns")
    items: list[dict] = []
    if isinstance(cols, dict):
        for val in cols.values():
            if isinstance(val, list):
                items.extend(v for v in val if isinstance(v, dict))
    elif isinstance(cols, list):
        items = [c for c in cols if isinstance(c, dict)]

    result: list[tuple[str, str, str | None, str]] = []
    seen: set[str] = set()
    for item in items:
        raw_key = item.get("key") or item.get("fieldKey")
        if not raw_key:
            continue
        key = str(raw_key).strip()
        lower = key.lower()
        if lower in _DIRECTION_KEYS and key == key.upper():
            key = lower
        if key in seen:
            continue
        seen.add(key)
        label = item.get("label") or key
        if key in _DIRECTION_KEYS and str(label).upper() == key.upper():
            label = f"{key.upper()} 向"
        if key in _DIRECTION_KEYS:
            value_type = "number"
        else:
            value_type = "text" if str(item.get("input") or "").lower() in ("select", "text", "textarea") else "number"
        result.append((key, str(label), item.get("unit"), value_type))
    return result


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
    """改显示名/单位/方向/启停。改了就算本地覆盖，后续同步不覆盖它。

    owner_key 为空时，同一字段在所有 owner（各平台）上的行一起覆盖，保证口径一致。
    """
    stmt = select(StructureField).where(StructureField.module_key == module_key, StructureField.field_key == field_key)
    if owner_key is not None:
        stmt = stmt.where(StructureField.owner_key == owner_key)
    fields = list(session.execute(stmt).scalars())
    if not fields:
        raise LookupError("字段不存在")
    for field in fields:
        if label is not None:
            field.label_override = label
        if unit is not None:
            field.unit_override = unit
        if direction is not None:
            field.direction = direction
        if is_active is not None:
            field.is_active = is_active
    return fields[0]


def list_fields(session: Session, module_key: str, owner_key: str | None = None) -> list[StructureField]:
    stmt = select(StructureField).where(StructureField.module_key == module_key)
    if owner_key is not None:
        stmt = stmt.where(StructureField.owner_key == owner_key)
    rows = list(session.execute(stmt.order_by(StructureField.sort_no, StructureField.id)).scalars())
    if owner_key is not None:
        return rows
    # 不带 owner 时按 field_key 归并（同一字段在各平台各有一份元数据）：有本地覆盖的优先
    merged: dict[str, StructureField] = {}
    for row in rows:
        cur = merged.get(row.field_key)
        if cur is None:
            merged[row.field_key] = row
            continue
        if cur.label_override is None and row.label_override is not None:
            cur.label_override = row.label_override
            cur.auto_label = row.auto_label
        if cur.unit_override is None and row.unit_override is not None:
            cur.unit_override = row.unit_override
            cur.auto_unit = row.auto_unit
        cur.direction = cur.direction or row.direction
    return list(merged.values())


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