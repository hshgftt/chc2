from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import get_actor, session_dep
from app.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models import Revision, UserAccount
from app.schemas import DecisionIn, PublishIn, RestoreIn, RevisionOut, RevisionsOut, SubmitIn
from app.services import approval as ap
from app.services import authz
from app.services import versioning as vs
from app.services.planning import revision_out
from app.views import scope_domains

router = APIRouter(tags=["版本与审批"])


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
    """管理员直接发布（兜底/导入）：发布后自动克隆下一版草稿。

    普通用户的升版走 POST /revisions/{id}/submit → POST /approvals/{id}/approve。
    """
    if not actor.is_admin:
        raise ForbiddenError("仅管理员可直接发布；普通用户请提交审批", code="ADMIN_ONLY")
    rev = session.get(Revision, revision_id)
    if rev is None:
        raise HTTPException(status_code=404, detail="版本不存在")
    if rev.rev_no > 1 and not (payload.reason or "").strip():
        raise HTTPException(status_code=400, detail="第 2 版起必须填写升版原因")
    vs.publish(session, rev, payload.reason, actor.id)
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
    authz.require(session, actor, rev.scope_type, rev.scope_id, authz.ACTION_EDIT, scope_domains(rev.scope_type))
    draft = vs.ensure_draft(session, rev.scope_type, rev.scope_id, actor.id)
    session.commit()
    return revision_out(draft, editable=True)


@router.post("/revisions/{revision_id}/submit")
def submit_revision(
    revision_id: str,
    payload: SubmitIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """提交审批：draft → pending_review；冻结引用；通知审批人。"""
    rev = session.get(Revision, revision_id)
    if rev is None:
        raise NotFoundError("版本不存在")
    authz.require(session, actor, rev.scope_type, rev.scope_id, authz.ACTION_SUBMIT, scope_domains(rev.scope_type))
    approval = vs.submit(session, rev, actor, reason=payload.reason, comment=payload.comment)
    session.commit()
    return {"revision": revision_out(rev, editable=True), "approval": ap.approval_out(session, approval)}


@router.post("/revisions/{revision_id}/cancel")
def cancel_revision(
    revision_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """撤销提交：pending_review → draft（提交人本人或管理员）。"""
    rev = session.get(Revision, revision_id)
    if rev is None:
        raise NotFoundError("版本不存在")
    approval = vs.cancel_submit(session, rev, actor)
    session.commit()
    return {"revision": revision_out(rev, editable=True), "approval": ap.approval_out(session, approval)}


@router.post("/revisions/{revision_id}/restore", response_model=RevisionsOut)
def restore_revision(
    revision_id: str,
    payload: RestoreIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """恢复历史版：把已发布历史版的值与引用写回当前草稿（覆盖草稿内容）。"""
    draft = session.get(Revision, revision_id)
    if draft is None:
        raise NotFoundError("版本不存在")
    authz.require(session, actor, draft.scope_type, draft.scope_id, authz.ACTION_EDIT, scope_domains(draft.scope_type))
    history = session.get(Revision, payload.from_revision_id)
    if history is None:
        raise NotFoundError("历史版本不存在")
    vs.restore_from_history(session, draft, history, actor)
    session.commit()
    return {"revision": revision_out(draft, editable=True), "next_draft": None}


@router.get("/approvals")
def list_approvals(
    status: str | None = None,
    scope_type: str | None = None,
    scope_id: str | None = None,
    todo: bool = False,
    mine: bool = False,
    limit: int = 100,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """审批单列表。todo=true 返回「待我审批」（pending 且我能审批且不是我提交的）。"""
    return ap.list_approvals(
        session,
        actor,
        status=status,
        scope_type=scope_type,
        scope_id=scope_id,
        todo=todo,
        mine=mine,
        limit=limit,
    )


@router.get("/approvals/{approval_id}")
def get_approval(
    approval_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    approval = ap.get_approval(session, approval_id)
    if approval is None:
        raise NotFoundError("审批单不存在")
    return ap.approval_out(session, approval)


@router.post("/approvals/{approval_id}/approve")
def approve_approval(
    approval_id: str,
    payload: DecisionIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    approval = ap.get_approval(session, approval_id)
    if approval is None:
        raise NotFoundError("审批单不存在")
    rev = session.get(Revision, approval.revision_id)
    if rev is None:
        raise NotFoundError("版本不存在")
    authz.require(session, actor, rev.scope_type, rev.scope_id, authz.ACTION_APPROVE, scope_domains(rev.scope_type))
    published, next_draft = vs.approve(session, approval, actor, comment=payload.comment)
    session.commit()
    return {
        "revision": revision_out(published, editable=True),
        "next_draft": revision_out(next_draft, editable=True),
        "approval": ap.approval_out(session, approval),
    }


@router.post("/approvals/{approval_id}/reject")
def reject_approval(
    approval_id: str,
    payload: DecisionIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    approval = ap.get_approval(session, approval_id)
    if approval is None:
        raise NotFoundError("审批单不存在")
    rev = session.get(Revision, approval.revision_id)
    if rev is None:
        raise NotFoundError("版本不存在")
    authz.require(session, actor, rev.scope_type, rev.scope_id, authz.ACTION_APPROVE, scope_domains(rev.scope_type))
    back = vs.reject(session, approval, actor, comment=payload.comment)
    session.commit()
    return {"revision": revision_out(back, editable=True), "approval": ap.approval_out(session, approval)}


@router.get("/approvals/{approval_id}/can_decide")
def can_decide(
    approval_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    approval = ap.get_approval(session, approval_id)
    if approval is None:
        raise NotFoundError("审批单不存在")
    rev = session.get(Revision, approval.revision_id)
    if rev is None:
        raise NotFoundError("版本不存在")
    can = authz.can(session, actor, rev.scope_type, rev.scope_id, authz.ACTION_APPROVE, scope_domains(rev.scope_type))
    if can and approval.submitted_by == actor.id:
        return {"can_decide": False, "reason": "不能审批自己提交的版本"}
    if not can:
        return {"can_decide": False, "reason": "没有审批权限"}
    if approval.status != "pending":
        return {"can_decide": False, "reason": "审批单已处理"}
    return {"can_decide": True, "reason": None}