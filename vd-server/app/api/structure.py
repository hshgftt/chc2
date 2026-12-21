from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, session_dep
from app.models import Platform, StructureField, StructureRow, UserAccount
from app.module_catalog import MODULE_LABELS, row_name
from app.schemas import FieldIn, FieldOut, FieldPatch, StructureSyncIn
from app.services import structure as st

router = APIRouter(tags=["结构层"])


@router.post("/platforms/{platform_id}/structure/sync")
def sync_structure(
    platform_id: str,
    payload: StructureSyncIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """把外部 /platform_structure_schema 的 data 原样提交。

    加平台、加方案、加减振器类型、加衬套 → 一律不用改代码。
    本地改过的字段名/单位不会被覆盖。
    """
    result = st.sync_platform_structure(session, platform_id, payload.data)
    session.commit()
    return result


@router.get("/platforms/{platform_id}/structure")
def get_structure(
    platform_id: str,
    module_key: str | None = None,
    session: Session = Depends(session_dep),
):
    stmt = select(StructureRow).where(
        StructureRow.owner_key == platform_id,
        StructureRow.is_active.is_(True),
    )
    if module_key:
        stmt = stmt.where(StructureRow.module_key == module_key)
    rows = list(session.execute(stmt.order_by(StructureRow.module_key, StructureRow.sort_no)).scalars())

    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row.module_key, []).append(
            {
                "row_id": row.id,
                "section_key": row.section_key,
                "row_key": row.row_key,
                "name": (row.attrs or {}).get("_name") or row_name(row.module_key, row.attrs or {}, row.row_key),
                "attrs": {k: v for k, v in (row.attrs or {}).items() if not k.startswith("_")},
            }
        )
    return {
        "platform_id": platform_id,
        "modules": [
            {"module_key": key, "label": MODULE_LABELS.get(key, key), "rows": value}
            for key, value in grouped.items()
        ],
    }


@router.get("/structures/{module_key}/fields", response_model=list[FieldOut])
def list_fields(module_key: str, session: Session = Depends(session_dep)):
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
        for f in st.list_fields(session, module_key)
    ]


@router.patch("/structures/{module_key}/fields/{field_key}", response_model=FieldOut)
def patch_field(
    module_key: str,
    field_key: str,
    payload: FieldPatch,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """本地覆盖：改中文名、单位、方向、启停。改过之后同步不再覆盖。"""
    try:
        field = st.update_field_override(
            session,
            module_key,
            field_key,
            label=payload.label,
            unit=payload.unit,
            direction=payload.direction,
            is_active=payload.is_active,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    session.commit()
    return FieldOut(
        field_key=field.field_key,
        label=field.display_label,
        unit=field.display_unit,
        value_type=field.value_type,
        direction=field.direction,
        sort_no=field.sort_no,
        source=field.source,
    )


@router.post("/structures/fields", response_model=FieldOut, status_code=201)
def add_local_field(
    payload: FieldIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """本地补录接口没有的字段（source=local，同步不会清掉）。"""
    field = st.register_local_field(
        session,
        payload.module_key,
        payload.field_key,
        payload.label,
        payload.unit,
        value_type=payload.value_type,
        direction=payload.direction,
    )
    session.commit()
    return FieldOut(
        field_key=field.field_key,
        label=field.display_label,
        unit=field.display_unit,
        value_type=field.value_type,
        direction=field.direction,
        sort_no=field.sort_no,
        source=field.source,
    )


@router.get("/platforms/{platform_id}/structure/row")
def get_row(
    platform_id: str,
    module_key: str,
    section_key: str = "",
    row_key: str = Query(...),
    session: Session = Depends(session_dep),
):
    row = session.execute(
        select(StructureRow).where(
            StructureRow.owner_key == platform_id,
            StructureRow.module_key == module_key,
            StructureRow.section_key == section_key,
            StructureRow.row_key == row_key,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="结构行不存在")
    platform = session.get(Platform, platform_id)
    return {
        "row_id": row.id,
        "module_key": row.module_key,
        "row_key": row.row_key,
        "section_key": row.section_key,
        "attrs": row.attrs,
        "platform": platform.name if platform else None,
        "fields": [f.field_key for f in st.list_fields(session, module_key) if f.is_active],
    }