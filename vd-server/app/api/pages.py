from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import get_actor, session_dep
from app.models import PageNote, Revision, SubProject, UserAccount, new_id
from app.schemas import (
    CellBatchIn,
    NoteIn,
    PageView,
    RefPinIn,
    SourceIn,
)
from app.services import pageview as pv
from app.services import versioning as vs

router = APIRouter(tags=["页面装配"])


@router.get("/sub-projects/{sub_project_id}/pages/{page_key}", response_model=PageView)
def get_page(
    sub_project_id: str,
    page_key: str,
    revision: str | None = Query(default="current", description="current / latest / draft / 版本 id"),
    ref_revision: str | None = Query(default=None, description="临时预览某版开发策划，不落库"),
    session: Session = Depends(session_dep),
):
    return pv.build_page(session, page_key, sub_project_id, revision, ref_revision)


@router.put("/sub-projects/{sub_project_id}/pages/{page_key}/cells", response_model=PageView)
def put_cells(
    sub_project_id: str,
    page_key: str,
    payload: CellBatchIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """批量 upsert 值：一格一条 (row, field, dim)，唯一约束保证幂等。"""
    rev = _require_draft(session, sub_project_id)
    try:
        pv.write_cells(session, rev.id, C.SCOPE_SUB_TARGET, payload.items)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return pv.build_page(session, page_key, sub_project_id, "draft")


@router.put("/sub-projects/{sub_project_id}/pages/{page_key}/sources", response_model=PageView)
def put_sources(
    sub_project_id: str,
    page_key: str,
    sources: list[SourceIn],
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    rev = _require_draft(session, sub_project_id)
    try:
        pv.put_sources(session, rev.id, sub_project_id, sources)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return pv.build_page(session, page_key, sub_project_id, "draft")


@router.post("/sub-projects/{sub_project_id}/pages/{page_key}/bds-fill")
def bds_fill(
    sub_project_id: str,
    page_key: str,
    cg_height_mm: float | None = None,
    driving_style: str | None = None,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    rev = _require_draft(session, sub_project_id)
    sub = session.get(SubProject, sub_project_id)
    if cg_height_mm is None or driving_style is None:
        published = vs.latest_published(session, C.SCOPE_PROJECT, sub.project_id)
        ref_id = published.id if published else None
        derived = pv._project_derived(session, sub, ref_id)
        cg_height_mm = cg_height_mm if cg_height_mm is not None else derived.get("cg_height_mm")
        driving_style = driving_style or pv.driving_style_of(session, sub.project_id, ref_id)
    result = pv.apply_bds(session, rev.id, sub_project_id, cg_height_mm, driving_style)
    session.commit()
    return result


@router.put("/sub-projects/{sub_project_id}/pages/{page_key}/pin")
def pin_reference(
    sub_project_id: str,
    page_key: str,
    payload: RefPinIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """引用钉在版本上：发布后随之冻结，读历史版天然拿到当时的引用版。

    传 `ref_revision_id=null` 表示取消钉住，回到「跟随最新已发布」。
    """
    rev = _require_draft(session, sub_project_id)
    try:
        pin = pv.pin_reference(session, rev.id, payload.ref_revision_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return {
        "revision_id": rev.id,
        "ref_revision_id": pin.ref_revision_id if pin else None,
    }


@router.post("/sub-projects/{sub_project_id}/pages/{page_key}/notes", status_code=201)
def add_note(
    sub_project_id: str,
    page_key: str,
    payload: NoteIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    rev = _require_draft(session, sub_project_id)
    note = PageNote(
        id=new_id(),
        revision_id=rev.id,
        page_key=page_key,
        panel_key=payload.panel_key,
        row_id=payload.row_id,
        note_type=payload.note_type,
        content=payload.content,
        attachment_id=payload.attachment_id,
    )
    session.add(note)
    session.commit()
    return {"note_id": note.id}


def _require_draft(session: Session, sub_project_id: str) -> Revision:
    sub = session.get(SubProject, sub_project_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="子项目不存在")
    rev = vs.resolve_revision(session, C.SCOPE_SUB_TARGET, sub_project_id, "current")
    if rev is not None and rev.status != C.REV_DRAFT:
        raise HTTPException(status_code=409, detail="已发布版本不可修改，请先升版")
    return rev or vs.require_draft(session, C.SCOPE_SUB_TARGET, sub_project_id, "current")