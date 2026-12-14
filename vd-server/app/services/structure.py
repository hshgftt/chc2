"""结构同步：外部 JSON → 快照 + 行 + 字段。

关键约束：
- 快照原样存，解析结果可随时按 schemaVersion 重建；
- 同步只覆盖 auto_label / auto_unit，本地改过的 label_zh / unit 和 source='local' 的字段不动；
- 新增平台、新增方案、新增减振器类型、新增衬套/硬点行，一律不需要改代码或加表。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import (
    Platform,
    PlatformDamperType,
    PlatformScheme,
    StructureField,
    StructureRow,
    StructureSnapshot,
    new_id,
)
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

    snapshot = StructureSnapshot(
        id=new_id(),
        platform_id=platform_id,
        schema_version=str(data.get("schemaVersion") or "unknown"),
        payload=data,
    )
    session.add(snapshot)
    session.flush()

    detail = _pick_detail(data, platform)
    modules = (detail or {}).get("modules") or {}

    rows_written = 0
    for module_key, module in modules.items():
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
                        catalog_version=snapshot.schema_version,
                        sort_no=rows_written,
                    )
                )
            else:
                existing.attrs = attrs
                existing.catalog_version = snapshot.schema_version
                existing.is_active = True
            rows_written += 1

        # 字段：优先用 moduleCatalog，没有就从行数据反推
        for field_key, label, unit in _catalog_fields(data, module_key):
            _upsert_field(session, module_key, field_key, label or field_key, unit)
        for row in module.get("rows") or []:
            if isinstance(row, dict):
                for field_key, label, unit in derive_field_keys(module_key, row):
                    _upsert_field(session, module_key, field_key, label or field_key, unit)

    _sync_schemes(session, platform, modules)
    session.flush()
    return {
        "snapshot_id": snapshot.id,
        "schema_version": snapshot.schema_version,
        "modules": len(modules),
        "rows": rows_written,
    }


def _pick_detail(data: dict, platform: Platform) -> dict | None:
    details = data.get("platformDetails") or {}
    if platform.external_platform_id is not None:
        detail = details.get(str(platform.external_platform_id))
        if detail:
            return detail
    if len(details) == 1:
        return next(iter(details.values()))
    for key, detail in details.items():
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
    module_key: str,
    field_key: str,
    label: str,
    unit: str | None,
    *,
    value_type: str = "number",
    direction: str | None = None,
    source: str = "external",
) -> StructureField:
    existing = session.execute(
        select(StructureField).where(
            StructureField.module_key == module_key, StructureField.field_key == field_key
        )
    ).scalar_one_or_none()
    if existing is None:
        max_sort = session.execute(
            select(StructureField.sort_no)
            .where(StructureField.module_key == module_key)
            .order_by(StructureField.sort_no.desc())
            .limit(1)
        ).scalar_one_or_none() or 0
        field = StructureField(
            id=new_id(),
            module_key=module_key,
            field_key=field_key,
            auto_label=label if source != "local" else None,
            auto_unit=unit if source != "local" else None,
            label_zh=label if source == "local" else None,
            unit=unit if source == "local" else None,
            value_type=value_type,
            direction=direction,
            source=source,
            sort_no=max_sort + 10,
        )
        session.add(field)
        session.flush()
        return field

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
) -> StructureField:
    """本地补录字段：接口不认识，同步时不会被清掉。"""
    existing = session.execute(
        select(StructureField).where(
            StructureField.module_key == module_key, StructureField.field_key == field_key
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.label_zh = label
        existing.unit = unit or existing.unit
        existing.value_type = value_type
        existing.direction = direction or existing.direction
        existing.source = "local"
        existing.is_active = True
        return existing
    return _upsert_field(
        session,
        module_key,
        field_key,
        label,
        unit,
        value_type=value_type,
        direction=direction,
        source="local",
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
) -> StructureField:
    """改显示名/单位/方向/启停。改了就算本地覆盖，后续同步不覆盖它。"""
    field = session.execute(
        select(StructureField).where(
            StructureField.module_key == module_key, StructureField.field_key == field_key
        )
    ).scalar_one_or_none()
    if field is None:
        raise LookupError("字段不存在")
    if label is not None:
        field.label_zh = label
    if unit is not None:
        field.unit = unit
    if direction is not None:
        field.direction = direction
    if is_active is not None:
        field.is_active = is_active
    return field


def list_fields(session: Session, module_key: str) -> list[StructureField]:
    return list(
        session.execute(
            select(StructureField)
            .where(StructureField.module_key == module_key)
            .order_by(StructureField.sort_no)
        ).scalars()
    )


def module_label(module_key: str) -> str:
    return MODULE_LABELS.get(module_key, module_key)


def _sync_schemes(session: Session, platform: Platform, modules: dict) -> None:
    """悬架/动力总成方案、减振器类型从结构行同步，作为项目里可选的维度。"""
    for module_key, domain in (("suspension", "suspension"), ("powertrain", "powertrain")):
        for row in (modules.get(module_key) or {}).get("rows") or []:
            if not isinstance(row, dict):
                continue
            category = row.get("category") or ""
            scheme_name = row.get("suspensionScheme") or row.get("ptName") or ""
            scheme_type = row.get("suspensionType") or row.get("ptType")
            if not category or not scheme_name:
                continue
            exists = session.execute(
                select(PlatformScheme).where(
                    PlatformScheme.platform_id == platform.id,
                    PlatformScheme.domain == domain,
                    PlatformScheme.category == category,
                    PlatformScheme.scheme_type == scheme_type,
                    PlatformScheme.scheme_name == scheme_name,
                )
            ).scalar_one_or_none()
            if exists is None:
                session.add(
                    PlatformScheme(
                        id=new_id(),
                        platform_id=platform.id,
                        domain=domain,
                        category=category,
                        scheme_type=scheme_type,
                        scheme_name=scheme_name,
                        track_width_text=row.get("trackWidth"),
                    )
                )

    for row in (modules.get("damper") or {}).get("rows") or []:
        if not isinstance(row, dict):
            continue
        damper_type = row.get("damperType")
        if not damper_type:
            continue
        exists = session.execute(
            select(PlatformDamperType).where(
                PlatformDamperType.platform_id == platform.id, PlatformDamperType.damper_type == damper_type
            )
        ).scalar_one_or_none()
        if exists is None:
            session.add(PlatformDamperType(id=new_id(), platform_id=platform.id, damper_type=damper_type))
    session.flush()


def field_category(module_key: str) -> str:
    """给前端分组用：同一个模块的字段来自同一份结构。"""
    return MODULE_LABELS.get(module_key, module_key)


# 兼容旧引用
__all__ = [
    "sync_platform_structure",
    "register_local_field",
    "update_field_override",
    "list_fields",
    "module_label",
    "MODULE_NAME_FIELDS",
]