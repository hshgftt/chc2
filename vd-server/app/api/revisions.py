from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import get_actor, session_dep
from app.models import Revision, UserAccount
from app.schemas import PublishIn, RevisionOut
from app.services import versioning as vs
from app.services.planning import revision_out

router = APIRouter(tags=["版本"])


@router.get("/projects/{project_id}/revisions", response_model=list[RevisionOut])
def list_project_revisions(project_id: str, session: Session = Depends(session_dep)):
    return [revision_out(r, editable=True) for r in vs.list_revisions(session, C.SCOPE_PROJECT, project_id)]


@router.get("/sub-projects/{sub_project_id}/revisions", response_model=list[RevisionOut])
def list_target_revisions(sub_project_id: str, session: Session = Depends(session_dep)):
    return [revision_out(r, editable=True) for r in vs.list_revisions(session, C.SCOPE_SUB_PROJECT, sub_project_id)]


@router.post("/revisions/{revision_id}/publish", response_model=RevisionOut)
def publish(
    revision_id: str,
    payload: PublishIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """升版 = 把草稿发布归档（v2 不再存 superseded：同 scope 下 rev_no 最大的 published 即当前生效版）。

    没有"归档到快照表 + 清空活跃版"这一步：草稿行本身就是新版本的完整内容，
    发布只是换状态，回滚/对比都靠 revision_id 查。目标定义发布时引用冻结为 pinned。
    """
    rev = session.get(Revision, revision_id)
    if rev is None:
        raise HTTPException(status_code=404, detail="版本不存在")
    if rev.rev_no > 1 and not (payload.reason or "").strip():
        raise HTTPException(status_code=400, detail="第 2 版起必须填写升版原因")
    try:
        vs.publish(session, rev, payload.reason, actor.id)
    except vs.RevisionLocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    session.commit()
    return revision_out(rev, editable=True)


@router.post("/revisions/{revision_id}/draft", response_model=RevisionOut)
def open_draft(
    revision_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """在当前作用域开一条草稿（已存在则直接返回），内容从最新已发布版克隆。"""
    rev = session.get(Revision, revision_id)
    if rev is None:
        raise HTTPException(status_code=404, detail="版本不存在")
    draft = vs.ensure_draft(session, rev.scope_type, rev.scope_id, actor.id)
    session.commit()
    return revision_out(draft, editable=True)