from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import session_dep
from app.models import Platform, VehicleRef
from app.schemas import BrandOut, DamperTypeOut, PlatformOut, SchemeOut, VehicleOut
from app.services import structure as st

router = APIRouter(tags=["基础数据"])


@router.get("/brands", response_model=list[BrandOut])
def list_brands():
    """品牌是体系常量（不建表）：字典接口保持原形状，前端不用改。"""
    return [BrandOut(code=code, name=name, sort_no=idx) for idx, (code, name) in enumerate(C.BRANDS)]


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
    """悬架 / 动力总成方案：从 structure_row(suspension / powertrain) 派生，不单独建表。"""
    rows = st.derive_schemes(session, platform_id, domain=domain, category=category)
    return [SchemeOut(**row) for row in rows]


@router.get("/platforms/{platform_id}/damper-types", response_model=list[DamperTypeOut])
def list_damper_types(platform_id: str, session: Session = Depends(session_dep)):
    """减振器类型：从 structure_row(damper) 派生。"""
    return [DamperTypeOut(damper_type=name) for name in st.derive_damper_types(session, platform_id)]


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