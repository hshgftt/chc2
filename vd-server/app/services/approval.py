"""审批单查询与出参（v2 二期）：审批流状态机本身在 versioning.py。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import Approval, Revision, UserAccount
from app.services import authz
from app.views import scope_domains

STATUS_LABELS = {
    "pending": "待审批",
    "approved": "已通过",
    "rejected": "已驳回",
    "cancelled": "已撤销",
}


def get_approval(session: Session, approval_id: str) -> Approval | None:
    return session.get(Approval, approval_id)


def _name(session: Session, user_id: str | None) -> str | None:
    if not user_id:
        return None
    user = session.get(UserAccount, user_id)
    return user.name if user else None


def approval_out(session: Session, approval: Approval, actor: UserAccount | None = None) -> dict:
    rev = session.get(Revision, approval.revision_id)
    scope_type = rev.scope_type if rev else ""
    scope_id = rev.scope_id if rev else ""
    can_decide = False
    if actor is not None and approval.status == "pending" and rev is not None:
        can = authz.can(session, actor, rev.scope_type, rev.scope_id, authz.ACTION_APPROVE, scope_domains(rev.scope_type))
        can_decide = bool(can and approval.submitted_by != actor.id)
    return {
        "id": approval.id,
        "revision_id": approval.revision_id,
        "scope_type": scope_type,
        "scope_id": scope_id,
        "scope_label": C.SCOPE_LABELS.get(scope_type, scope_type),
        "rev_no": rev.rev_no if rev else None,
        "revision_status": rev.status if rev else None,
        "status": approval.status,
        "status_label": STATUS_LABELS.get(approval.status, approval.status),
        "reason": approval.reason,
        "comment": approval.comment,
        "submitted_by": approval.submitted_by,
        "submitted_by_name": _name(session, approval.submitted_by),
        "submitted_at": approval.submitted_at.isoformat() if approval.submitted_at else None,
        "decided_by": approval.decided_by,
        "decided_by_name": _name(session, approval.decided_by),
        "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        "decision_comment": approval.decision_comment,
        "can_decide": can_decide,
    }


def list_approvals(
    session: Session,
    actor: UserAccount,
    *,
    status: str | None = None,
    scope_type: str | None = None,
    scope_id: str | None = None,
    todo: bool = False,
    mine: bool = False,
    limit: int = 100,
) -> dict:
    stmt = select(Approval, Revision).join(Revision, Approval.revision_id == Revision.id)
    if status:
        stmt = stmt.where(Approval.status == status)
    if scope_type:
        stmt = stmt.where(Revision.scope_type == scope_type)
    if scope_id:
        stmt = stmt.where(Revision.scope_id == scope_id)
    if mine:
        stmt = stmt.where(Approval.submitted_by == actor.id)
    stmt = stmt.order_by(Approval.submitted_at.desc(), Approval.id.desc())
    rows = list(session.execute(stmt).all())

    items: list[dict] = []
    for approval, _rev in rows:
        data = approval_out(session, approval, actor)
        if todo:
            if not data["can_decide"]:
                continue
        items.append(data)
        if len(items) >= max(1, min(limit, 300)):
            break
    return {"items": items, "total": len(items)}