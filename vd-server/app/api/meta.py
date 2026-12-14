from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import session_dep
from app.models import Brand, Platform, PlatformDamperType, PlatformScheme, VehicleRef
from app.schemas import BrandOut, DamperTypeOut, PlatformOut, SchemeOut, VehicleOut

router = APIRouter(tags=["基础数据"])


@router.get("/brands", response_model=list[BrandOut])
def list_brands(session: Session = Depends(session_dep)):
    return list(session.execute(select(Brand).where(Brand.is_active.is_(True)).order_by(Brand.sort_no)).scalars())


@router.get("/platforms", response_model=list[PlatformOut])
def list_platforms(session: Session = Depends(session_dep)):
    return list(session.execute(select(Platform).order_by(Platform.sort_no)).scalars())


@router.get("/platforms/{platform_id}/schemes", response_model=list[SchemeOut])
def list_schemes(
    platform_id: str,
    domain: str | None = Query(default=None, description="suspension / powertrain"),
    category: str | None = None,
    session: Session = Depends(session_dep),
):
    stmt = select(PlatformScheme).where(PlatformScheme.platform_id == platform_id)
    if domain:
        stmt = stmt.where(PlatformScheme.domain == domain)
    if category:
        stmt = stmt.where(PlatformScheme.category == category)
    return list(session.execute(stmt.order_by(PlatformScheme.sort_no)).scalars())


@router.get("/platforms/{platform_id}/damper-types", response_model=list[DamperTypeOut])
def list_damper_types(platform_id: str, session: Session = Depends(session_dep)):
    return list(
        session.execute(
            select(PlatformDamperType)
            .where(PlatformDamperType.platform_id == platform_id)
            .order_by(PlatformDamperType.sort_no)
        ).scalars()
    )


@router.get("/meta/catalog")
def get_catalog():
    """体系常量下发给前端，前端不再抄一份 20 项/10 节点/16 阶段。
    增删事项只改 constants.py，前后端同时生效。
    """
    return {
        "work_stage_items": [{"code": c, "label": l} for c, l in C.WORK_STAGE_ITEMS],
        "process_control_stages": [
            {"code": code, "label": label, "items": [{"code": c, "label": l} for c, l in items]}
            for code, label, items in C.PROCESS_CONTROL_STAGES
        ],
        "milestone_nodes": [{"code": c, "label": l} for c, l in C.MILESTONE_NODES],
        "stages": [{"code": c, "label": l} for c, l in C.STAGES],
        "tuning_domains": [{"code": c, "label": l} for c, l in C.TUNING_DOMAINS],
        "tuning_result_kinds": [{"code": c, "label": l} for c, l in C.TUNING_RESULT_KINDS.items()],
        "market_positions": C.MARKET_POSITIONS,
        "check_states": C.CHECK_STATES,
        "project_categories": C.PROJECT_CATEGORIES,
        "perf_improve_directions": [{"code": c, "label": l} for c, l in C.PERF_IMPROVE_DIRECTIONS],
        "damper_types": C.DAMPER_TYPES,
        "field_forms": [
            "plain", "lte", "gte", "pm", "range_closed", "range_lo_open", "range_hi_open", "formula_gte", "text",
        ],
    }


@router.get("/vehicles", response_model=list[VehicleOut])
def list_vehicles(
    q: str | None = Query(default=None, description="按名称模糊搜索"),
    limit: int = 50,
    session: Session = Depends(session_dep),
):
    stmt = select(VehicleRef)
    if q:
        stmt = stmt.where(VehicleRef.full_name.like(f"%{q}%"))
    return list(session.execute(stmt.order_by(VehicleRef.full_name).limit(limit)).scalars())