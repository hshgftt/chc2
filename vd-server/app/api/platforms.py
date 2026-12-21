"""平台开发 8 个页面 + 车型看板。

平台页与车型页共用同一套引擎：页面配方在 views.py，行在 structure_row，
值在 metric_value / vehicle_source / form_value / note。这里只做"取版本 → 装配 → 写"。
写操作统一：权限校验（页面配方声明的业务域）→ 草稿校验（审批中锁写）→ 写入（乐观锁）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import get_actor, session_dep
from app.models import Platform, Revision, UserAccount
from app.schemas import (
    CellBatchIn,
    FormBatchIn,
    NoteIn,
    PageView,
    SourceIn,
)
from app.services import authz
from app.services import pageview as pv
from app.services import versioning as vs

router = APIRouter(tags=["平台开发"])


@router.get("/platforms")
def list_platforms(session: Session = Depends(session_dep)):
    result = []
    for platform in session.execute(select(Platform).order_by(Platform.sort_no)).scalars():
        draft = vs.get_draft(session, C.SCOPE_PLATFORM, platform.id)
        pending = vs.resolve_revision(session, C.SCOPE_PLATFORM, platform.id, "current")
        published = vs.latest_published(session, C.SCOPE_PLATFORM, platform.id)
        result.append(
            {
                "id": platform.id,
                "code": platform.code,
                "name": platform.name,
                "platform_type": platform.platform_type,
                "status": platform.status,
                "draft_rev_no": draft.rev_no if draft else None,
                "pending_rev_no": pending.rev_no if pending and pending.status == C.REV_PENDING_REVIEW else None,
                "published_rev_no": published.rev_no if published else None,
            }
        )
    return result


@router.get("/platforms/{platform_id}/pages/{page_key}", response_model=PageView)
def get_platform_page(
    platform_id: str,
    page_key: str,
    revision: str | None = Query(default="current", description="current / latest / draft / 版本 id"),
    session: Session = Depends(session_dep),
):
    view = pv.build_platform_page(session, page_key, platform_id, revision)
    # 首次访问会自动补一条草稿（ensure_draft 里 flush 过），读接口必须 commit 落库
    session.commit()
    return view


@router.put("/platforms/{platform_id}/pages/{page_key}/cells", response_model=PageView)
def put_cells(
    platform_id: str,
    page_key: str,
    payload: CellBatchIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    rev = _require_draft(session, platform_id, actor, page_key)
    try:
        pv.write_cells(session, rev.id, payload.items, actor.id, force=payload.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return pv.build_platform_page(session, page_key, platform_id, "draft")


@router.put("/platforms/{platform_id}/pages/{page_key}/sources", response_model=PageView)
def put_sources(
    platform_id: str,
    page_key: str,
    sources: list[SourceIn],
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    rev = _require_draft(session, platform_id, actor, page_key)
    try:
        pv.put_sources(session, rev.id, sources)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return pv.build_platform_page(session, page_key, platform_id, "draft")


@router.put("/platforms/{platform_id}/pages/{page_key}/form", response_model=PageView)
def put_form(
    platform_id: str,
    page_key: str,
    payload: FormBatchIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """表单值批量 upsert：基本信息、设计原则、仿真方案这些 key-value 页都走这里。"""
    rev = _require_draft(session, platform_id, actor, page_key)
    pv.write_form(session, rev.id, payload.items, actor.id, force=payload.force)
    session.commit()
    return pv.build_platform_page(session, page_key, platform_id, "draft")


@router.post("/platforms/{platform_id}/pages/{page_key}/compose-scheme", response_model=PageView)
def compose_scheme(
    platform_id: str,
    page_key: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """按「悬架方案 + 动力总成方案」重算平台方案，写回本页表单值。"""
    rev = _require_draft(session, platform_id, actor, page_key)
    text = pv.compose_platform_scheme(session, platform_id)
    pv.write_form(
        session,
        rev.id,
        [
            type(
                "FormValue",
                (),
                {"page_key": "platform-basic", "section_key": "input", "field_key": "platform_scheme", "value_text": text},
            )()
        ],
        actor.id,
    )
    session.commit()
    return pv.build_platform_page(session, page_key, platform_id, "draft")


@router.post("/platforms/{platform_id}/pages/{page_key}/notes", status_code=201)
def add_note(
    platform_id: str,
    page_key: str,
    payload: NoteIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    rev = _require_draft(session, platform_id, actor, page_key)
    note = pv.add_note(session, rev.id, page_key, payload, actor.id)
    session.commit()
    return {"note_id": note.id}


@router.get("/platforms/{platform_id}/revisions")
def list_platform_revisions(platform_id: str, session: Session = Depends(session_dep)):
    from app.services.planning import revision_out

    return [revision_out(r, editable=True) for r in vs.list_revisions(session, C.SCOPE_PLATFORM, platform_id)]


@router.get("/dashboard")
def dashboard(session: Session = Depends(session_dep)):
    """车型看板：一行一个子项目，字段实时派生，不另存一份汇总表。"""
    return {
        "rows": pv.build_dashboard(session),
        "columns": [
            {"key": "project_code", "label": "车型代号"},
            {"key": "sub_project_name", "label": "车系/子项目"},
            {"key": "perf_manager", "label": "项目性能主管"},
            {"key": "brand", "label": "品牌"},
            {"key": "platform_name", "label": "平台"},
            {"key": "sales_region", "label": "销售地区"},
            {"key": "drive_type", "label": "驱动形式"},
            {"key": "energy_type", "label": "能源形式"},
            {"key": "steering_type", "label": "转向系统类型"},
            {"key": "rear_steer_type", "label": "后转类型"},
            {"key": "platform_docs_version", "label": "体系文件版本"},
        ],
    }


def _require_draft(session: Session, platform_id: str, actor: UserAccount, page_key: str) -> Revision:
    platform = session.get(Platform, platform_id)
    if platform is None:
        raise HTTPException(status_code=404, detail="平台不存在")
    authz.require_page_edit(session, actor, C.SCOPE_PLATFORM, platform_id, page_key)
    return vs.require_draft(session, C.SCOPE_PLATFORM, platform_id, "current")