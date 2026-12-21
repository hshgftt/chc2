"""版本服务：草稿、升版、审批流、恢复历史、只读校验、内容克隆（v2 版本层）。

规则很硬：
- 每个 scope 同时只有一条 draft / pending_review（部分唯一索引保证）；
- 草稿第一次被写时从「最新已发布版」克隆，用户感觉不到"建草稿"这一步；
- published 版本任何写操作都返回 409，归档不可变由服务层强制；
- 不再存 superseded：同一 scope 下 rev_no 最大的 published 就是当前生效版；
- 审批流：draft --submit--> pending_review --approve--> published（通过后自动克隆下一版草稿）
  pending_review --reject--> draft；pending_review --cancel--> draft；禁止自审；
  提交时冻结引用，复制型引用在上游未发布时阻断提交；被驳回/撤销的版本不能写（pending 期间锁写）；
- 恢复历史版：把已发布历史版的全部值层内容与引用写回当前草稿（仅草稿可恢复，覆盖草稿内容）；
- 目标定义引用开发策划：发布时冻结为 pinned；升版克隆时重置为 follow_latest，
  last_seen_revision_id 记下上次冻结/看到的上游版本（读取本身不写库）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, inspect as sa_inspect, select
from sqlalchemy.orm import Session

from app import constants as C
from app.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models import (
    Approval,
    Attachment,
    FormRow,
    FormValue,
    MetricValue,
    Note,
    Revision,
    RevisionRef,
    SubProject,
    VehiclePartChoice,
    VehicleSource,
    new_id,
    utcnow,
)


class RevisionError(Exception):
    """兼容保留：版本相关业务错误。"""


class RevisionNotFound(NotFoundError):
    code = "REVISION_NOT_FOUND"
    default_detail = "版本不存在"


class RevisionLocked(ConflictError):
    code = "REVISION_LOCKED"
    default_detail = "当前版本状态不允许该操作"


REF_FOLLOW_LATEST = "follow_latest"
REF_PINNED = "pinned"

APPROVAL_PENDING = "pending"
APPROVAL_APPROVED = "approved"
APPROVAL_REJECTED = "rejected"
APPROVAL_CANCELLED = "cancelled"


# ------------------------------------------------------------------ 查询
def latest_published(session: Session, scope_type: str, scope_id: str) -> Revision | None:
    stmt = (
        select(Revision)
        .where(
            Revision.scope_type == scope_type,
            Revision.scope_id == scope_id,
            Revision.status == C.REV_PUBLISHED,
        )
        .order_by(Revision.rev_no.desc())
        .limit(1)
    )
    return session.execute(stmt).scalar_one_or_none()


def get_draft(session: Session, scope_type: str, scope_id: str) -> Revision | None:
    stmt = select(Revision).where(
        Revision.scope_type == scope_type,
        Revision.scope_id == scope_id,
        Revision.status == C.REV_DRAFT,
    )
    return session.execute(stmt).scalar_one_or_none()


def get_working(session: Session, scope_type: str, scope_id: str) -> Revision | None:
    """当前工作版本：draft 或 pending_review（两者互斥，部分唯一索引保证）。"""
    stmt = select(Revision).where(
        Revision.scope_type == scope_type,
        Revision.scope_id == scope_id,
        Revision.status.in_((C.REV_DRAFT, C.REV_PENDING_REVIEW)),
    )
    return session.execute(stmt).scalar_one_or_none()


def list_revisions(session: Session, scope_type: str, scope_id: str) -> list[Revision]:
    stmt = (
        select(Revision)
        .where(Revision.scope_type == scope_type, Revision.scope_id == scope_id)
        .order_by(Revision.rev_no.desc())
    )
    return list(session.execute(stmt).scalars())


def resolve_revision(
    session: Session,
    scope_type: str,
    scope_id: str,
    revision: str | None = None,
) -> Revision | None:
    """revision 参数：None/'latest' 取最新已发布；'draft'/'current' 取工作版（草稿或审批中）；
    否则按 id。"""
    if revision in (None, "", "latest"):
        return latest_published(session, scope_type, scope_id)
    if revision in ("draft", "current"):
        return get_working(session, scope_type, scope_id) or latest_published(session, scope_type, scope_id)
    rev = session.get(Revision, revision)
    if rev is None or rev.scope_type != scope_type or rev.scope_id != scope_id:
        raise RevisionNotFound(f"版本不存在或不属于该作用域: {revision}")
    return rev


def require_draft(session: Session, scope_type: str, scope_id: str, revision: str | None = None) -> Revision:
    """写操作入口：只有草稿可写；审批中的版本锁写。"""
    rev = resolve_revision(session, scope_type, scope_id, revision or "current")
    if rev is None:
        rev = ensure_draft(session, scope_type, scope_id)
    if rev.status == C.REV_PENDING_REVIEW:
        raise RevisionLocked("已提交审批，审批通过或撤销前不可修改")
    if rev.status != C.REV_DRAFT:
        raise RevisionLocked("已发布版本是归档快照，不可修改；请先升版生成新草稿")
    return rev


# ------------------------------------------------------------------ 引用（revision_ref）
def find_ref(
    session: Session,
    revision_id: str,
    ref_scope_type: str | None = None,
    ref_scope_id: str | None = None,
) -> RevisionRef | None:
    stmt = select(RevisionRef).where(RevisionRef.revision_id == revision_id)
    if ref_scope_type is not None:
        stmt = stmt.where(RevisionRef.ref_scope_type == ref_scope_type)
    if ref_scope_id is not None:
        stmt = stmt.where(RevisionRef.ref_scope_id == ref_scope_id)
    return session.execute(stmt.limit(1)).scalar_one_or_none()


def effective_ref_revision(session: Session, revision: Revision, ref_scope_type: str = C.SCOPE_PROJECT) -> str | None:
    """某版本实际生效的上游引用版本：pinned 用钉住的，follow_latest 现取上游最新已发布版。"""
    ref = find_ref(session, revision.id, ref_scope_type)
    if ref is not None and ref.mode == REF_PINNED and ref.ref_revision_id:
        return ref.ref_revision_id
    scope_id = ref.ref_scope_id if ref is not None else _default_ref_scope_id(session, revision)
    if scope_id is None:
        return None
    published = latest_published(session, ref_scope_type, scope_id)
    return published.id if published else None


def _default_ref_scope_id(session: Session, revision: Revision) -> str | None:
    """子项目版本默认引用的上游 = 它所属项目的开发策划。"""
    if revision.scope_type == C.SCOPE_SUB_PROJECT:
        sub = session.get(SubProject, revision.scope_id)
        return sub.project_id if sub else None
    return None


# ------------------------------------------------------------------ 草稿
def ensure_draft(session: Session, scope_type: str, scope_id: str, user_id: str | None = None) -> Revision:
    working = get_working(session, scope_type, scope_id)
    if working is not None:
        return working

    base = latest_published(session, scope_type, scope_id)
    next_no = (
        session.execute(
            select(func.max(Revision.rev_no)).where(
                Revision.scope_type == scope_type, Revision.scope_id == scope_id
            )
        ).scalar_one_or_none()
        or 0
    ) + 1

    draft = Revision(
        id=new_id(),
        scope_type=scope_type,
        scope_id=scope_id,
        rev_no=next_no,
        status=C.REV_DRAFT,
        based_on_revision_id=base.id if base else None,
        created_by=user_id,
    )
    session.add(draft)
    session.flush()  # 拿到 id 供克隆使用

    if base is not None:
        _clone_values(session, base.id, draft.id)
        if scope_type == C.SCOPE_SUB_PROJECT:
            _reset_ref_for_draft(session, base, draft)
    return draft


def _reset_ref_for_draft(session: Session, base: Revision, draft: Revision) -> None:
    """升版不复制旧 pin：新草稿重置 follow_latest，last_seen 记下上一版冻结的引用版本。"""
    old = find_ref(session, base.id, C.SCOPE_PROJECT)
    ref_scope_id = old.ref_scope_id if old is not None else _default_ref_scope_id(session, base)
    if ref_scope_id is None:
        return
    if old is not None and old.ref_revision_id:
        last_seen = old.ref_revision_id
    else:
        last_seen = effective_ref_revision(session, base)
    session.add(
        RevisionRef(
            id=new_id(),
            revision_id=draft.id,
            ref_scope_type=C.SCOPE_PROJECT,
            ref_scope_id=ref_scope_id,
            ref_revision_id=None,
            mode=REF_FOLLOW_LATEST,
            last_seen_revision_id=last_seen,
        )
    )
    session.flush()


def publish(
    session: Session,
    revision: Revision,
    reason: str | None,
    user_id: str | None,
) -> Revision:
    """管理员直接发布（兜底/导入）：发布后自动克隆下一版草稿。

    普通用户的升版走 submit → approve；此入口仅 admin 可用（路由层校验）。
    """
    if revision.status != C.REV_DRAFT:
        raise RevisionLocked("只有草稿可以升版")
    if revision.rev_no > 1 and not (reason or "").strip():
        raise BadRequestError("第 2 版起必须填写升版原因", code="REASON_REQUIRED")

    revision.status = C.REV_PUBLISHED
    revision.reason = reason
    revision.published_by = user_id
    revision.published_at = utcnow()
    revision.updated_at = utcnow()
    session.flush()
    if revision.scope_type == C.SCOPE_SUB_PROJECT:
        _freeze_ref(session, revision)
    # 发布后自动克隆下一版草稿（v2 §4.1）
    ensure_draft(session, revision.scope_type, revision.scope_id, user_id)
    _log_audit(session, revision, "revision.published", user_id, {"rev_no": revision.rev_no, "reason": reason})
    return revision


def _freeze_ref(session: Session, revision: Revision) -> None:
    """发布/提交即冻结引用：follow_latest 的在冻结这一刻解析成具体版本并钉住。"""
    ref_scope_id = _default_ref_scope_id(session, revision)
    if ref_scope_id is None:
        return
    ref = find_ref(session, revision.id, C.SCOPE_PROJECT, ref_scope_id)
    latest = latest_published(session, C.SCOPE_PROJECT, ref_scope_id)
    if latest is None:
        return
    if ref is None:
        ref = RevisionRef(
            id=new_id(),
            revision_id=revision.id,
            ref_scope_type=C.SCOPE_PROJECT,
            ref_scope_id=ref_scope_id,
            mode=REF_FOLLOW_LATEST,
        )
        session.add(ref)
    if ref.mode != REF_PINNED or ref.ref_revision_id is None:
        ref.mode = REF_PINNED
        ref.ref_revision_id = latest.id
    ref.last_seen_revision_id = ref.ref_revision_id
    session.flush()


# ------------------------------------------------------------------ 审批流
def _log_audit(session: Session, revision: Revision, event_type: str, actor_id: str | None, payload: dict | None = None) -> None:
    from app.services import audit as audit_svc

    audit_svc.log(session, "revision", revision.id, event_type, actor_id, payload or {})


def get_pending_approval(session: Session, revision_id: str) -> Approval | None:
    return session.execute(
        select(Approval)
        .where(Approval.revision_id == revision_id, Approval.status == APPROVAL_PENDING)
        .order_by(Approval.submitted_at.desc(), Approval.id.desc())
        .limit(1)
    ).scalar_one_or_none()


def submit(
    session: Session,
    revision: Revision,
    actor,
    *,
    reason: str | None = None,
    comment: str | None = None,
) -> Approval:
    """提交审批：草稿 → pending_review；冻结引用；上游未发布阻断；通知审批人；留痕。"""
    from app.services import notify as notify_svc

    if revision.status == C.REV_PENDING_REVIEW:
        raise RevisionLocked("该版本已在审批中")
    if revision.status != C.REV_DRAFT:
        raise RevisionLocked("只有草稿可以提交审批")

    reason_text = (reason if reason is not None else revision.reason) or ""
    reason_text = reason_text.strip()
    if revision.rev_no > 1 and not reason_text:
        raise BadRequestError("第 2 版起必须填写升版原因", code="REASON_REQUIRED")

    if revision.scope_type == C.SCOPE_SUB_PROJECT:
        ref_scope_id = _default_ref_scope_id(session, revision)
        ref = find_ref(session, revision.id, C.SCOPE_PROJECT, ref_scope_id) if ref_scope_id else None
        pinned_ok = bool(ref is not None and ref.mode == REF_PINNED and ref.ref_revision_id)
        if ref_scope_id is not None and not pinned_ok:
            if latest_published(session, C.SCOPE_PROJECT, ref_scope_id) is None:
                raise RevisionLocked(
                    "被引用的开发策划尚未发布，无法提交审批；请先发布开发策划",
                    code="UPSTREAM_NOT_PUBLISHED",
                )
        _freeze_ref(session, revision)

    revision.status = C.REV_PENDING_REVIEW
    if reason_text:
        revision.reason = reason_text
    revision.updated_at = utcnow()
    approval = Approval(
        id=new_id(),
        revision_id=revision.id,
        submitted_by=actor.id if actor is not None else None,
        submitted_at=utcnow(),
        reason=reason_text or None,
        comment=comment,
        status=APPROVAL_PENDING,
    )
    session.add(approval)
    session.flush()
    notify_svc.notify_submitted(session, revision, approval, actor)
    _log_audit(session, revision, "revision.submitted", actor.id if actor is not None else None, {
        "approval_id": approval.id,
        "rev_no": revision.rev_no,
        "reason": reason_text,
    })
    return approval


def _decision_precheck(session: Session, approval: Approval, actor) -> Revision:
    if approval.status != APPROVAL_PENDING:
        raise RevisionLocked("该审批单已处理，不能重复操作")
    rev = session.get(Revision, approval.revision_id)
    if rev is None:
        raise RevisionNotFound("版本不存在")
    if rev.status != C.REV_PENDING_REVIEW:
        raise RevisionLocked("版本不在待审批状态")
    if actor is not None and approval.submitted_by and approval.submitted_by == actor.id:
        raise ForbiddenError("不能审批自己提交的版本", code="SELF_APPROVAL_FORBIDDEN")
    return rev


def approve(session: Session, approval: Approval, actor, *, comment: str | None = None) -> tuple[Revision, Revision]:
    """审批通过：pending_review → published，冻结引用，自动克隆下一版草稿；返回 (已发布版, 新草稿)。"""
    from app.services import notify as notify_svc

    rev = _decision_precheck(session, approval, actor)
    approval.status = APPROVAL_APPROVED
    approval.decided_by = actor.id if actor is not None else None
    approval.decided_at = utcnow()
    approval.decision_comment = comment

    rev.status = C.REV_PUBLISHED
    rev.reason = approval.reason or rev.reason
    rev.published_by = actor.id if actor is not None else None
    rev.published_at = utcnow()
    rev.updated_at = utcnow()
    session.flush()
    if rev.scope_type == C.SCOPE_SUB_PROJECT:
        _freeze_ref(session, rev)
    next_draft = ensure_draft(session, rev.scope_type, rev.scope_id, actor.id if actor is not None else None)
    notify_svc.notify_decided(session, rev, approval, True, actor)
    _log_audit(session, rev, "revision.approved", actor.id if actor is not None else None, {
        "approval_id": approval.id,
        "rev_no": rev.rev_no,
        "comment": comment,
        "next_draft_id": next_draft.id,
    })
    return rev, next_draft


def reject(session: Session, approval: Approval, actor, *, comment: str | None) -> Revision:
    """驳回：pending_review → draft，驳回必须填写意见；通知提交人；留痕。"""
    from app.services import notify as notify_svc

    if not (comment or "").strip():
        raise BadRequestError("驳回必须填写意见", code="COMMENT_REQUIRED")
    rev = _decision_precheck(session, approval, actor)
    approval.status = APPROVAL_REJECTED
    approval.decided_by = actor.id if actor is not None else None
    approval.decided_at = utcnow()
    approval.decision_comment = comment
    rev.status = C.REV_DRAFT
    rev.updated_at = utcnow()
    session.flush()
    notify_svc.notify_decided(session, rev, approval, False, actor)
    _log_audit(session, rev, "revision.rejected", actor.id if actor is not None else None, {
        "approval_id": approval.id,
        "rev_no": rev.rev_no,
        "comment": comment,
    })
    return rev


def cancel_submit(session: Session, revision: Revision, actor) -> Approval:
    """撤销提交：提交人本人或管理员可撤销；pending_review → draft。"""
    from app.services import notify as notify_svc

    if revision.status != C.REV_PENDING_REVIEW:
        raise RevisionLocked("版本不在待审批状态")
    approval = get_pending_approval(session, revision.id)
    if approval is None:
        raise RevisionLocked("没有待处理的审批单")
    is_admin = bool(getattr(actor, "is_admin", False))
    if actor is not None and not is_admin and approval.submitted_by != actor.id:
        raise ForbiddenError("只有提交人或管理员可以撤销提交", code="FORBIDDEN")
    approval.status = APPROVAL_CANCELLED
    approval.decided_by = actor.id if actor is not None else None
    approval.decided_at = utcnow()
    revision.status = C.REV_DRAFT
    revision.updated_at = utcnow()
    session.flush()
    notify_svc.notify_cancelled(session, revision, approval, actor)
    _log_audit(session, revision, "revision.cancelled", actor.id if actor is not None else None, {
        "approval_id": approval.id,
        "rev_no": revision.rev_no,
    })
    return approval


# ------------------------------------------------------------------ 恢复历史版
def restore_from_history(session: Session, draft: Revision, history: Revision, actor) -> Revision:
    """把已发布历史版的全部值层内容与引用写回当前草稿（覆盖草稿现有内容）。

    只允许恢复到草稿；历史版本身永远只读。
    """
    if history.scope_type != draft.scope_type or history.scope_id != draft.scope_id:
        raise BadRequestError("只能恢复同一作用域的历史版本", code="SCOPE_MISMATCH")
    if history.id == draft.id:
        raise BadRequestError("不能恢复到当前版本自身")
    if history.status != C.REV_PUBLISHED:
        raise BadRequestError("只能恢复已发布的历史版本", code="NOT_PUBLISHED")
    if draft.status == C.REV_PENDING_REVIEW:
        raise RevisionLocked("已提交审批，不能恢复历史版本；请先撤销提交")
    if draft.status != C.REV_DRAFT:
        raise RevisionLocked("只能恢复到草稿")

    _clear_values(session, draft.id)
    _clone_values(session, history.id, draft.id)
    for ref in session.execute(select(RevisionRef).where(RevisionRef.revision_id == history.id)).scalars():
        session.add(
            RevisionRef(
                id=new_id(),
                revision_id=draft.id,
                ref_scope_type=ref.ref_scope_type,
                ref_scope_id=ref.ref_scope_id,
                ref_revision_id=ref.ref_revision_id,
                mode=ref.mode,
                last_seen_revision_id=ref.last_seen_revision_id,
            )
        )
    draft.based_on_revision_id = history.id
    draft.updated_at = utcnow()
    session.flush()
    _log_audit(session, draft, "revision.restored", actor.id if actor is not None else None, {
        "from_revision_id": history.id,
        "from_rev_no": history.rev_no,
        "into_rev_no": draft.rev_no,
    })
    return draft


def _clear_values(session: Session, revision_id: str) -> None:
    """清空某版本草稿的全部值层内容（含附件与引用），供「恢复历史版」覆盖。"""
    for model in (MetricValue, FormValue, FormRow, VehicleSource, VehiclePartChoice, Note, Attachment, RevisionRef):
        session.execute(delete(model).where(model.revision_id == revision_id))
    session.flush()


# ------------------------------------------------------------------ 克隆
def _clone_row(session: Session, obj, **overrides):
    mapper = sa_inspect(type(obj))
    fresh = type(obj)()
    for column in mapper.columns:
        key = column.key
        if key == "id":
            continue
        value = overrides.get(key, getattr(obj, key))
        setattr(fresh, key, value)
    fresh.id = new_id()
    # 克隆出的值行作为新草稿的初始内容，乐观锁版本从 1 开始
    if hasattr(fresh, "version"):
        fresh.version = 1
    session.add(fresh)
    return fresh


def _clone_values(session: Session, src_rev: str, dst_rev: str) -> None:
    """值层 6 张表 + 附件行全量克隆。

    附件随版本克隆（复用 storage_key），并把值层里对附件 id 的引用重映射到新附件。
    """
    attach_map: dict[str, str] = {}
    for att in session.execute(select(Attachment).where(Attachment.revision_id == src_rev)).scalars():
        fresh = _clone_row(session, att, revision_id=dst_rev)
        attach_map[att.id] = fresh.id

    def remap(attachment_id: str | None) -> str | None:
        if not attachment_id:
            return attachment_id
        return attach_map.get(attachment_id, attachment_id)

    for value in session.execute(select(MetricValue).where(MetricValue.revision_id == src_rev)).scalars():
        _clone_row(session, value, revision_id=dst_rev)

    for form in session.execute(select(FormValue).where(FormValue.revision_id == src_rev)).scalars():
        _clone_row(session, form, revision_id=dst_rev)

    for row in session.execute(select(FormRow).where(FormRow.revision_id == src_rev)).scalars():
        data = dict(row.data or {})
        if data.get("attachment_id"):
            data["attachment_id"] = remap(data["attachment_id"])
        _clone_row(session, row, revision_id=dst_rev, data=data)

    for source in session.execute(select(VehicleSource).where(VehicleSource.revision_id == src_rev)).scalars():
        _clone_row(session, source, revision_id=dst_rev, attachment_id=remap(source.attachment_id))

    for choice in session.execute(
        select(VehiclePartChoice).where(VehiclePartChoice.revision_id == src_rev)
    ).scalars():
        _clone_row(session, choice, revision_id=dst_rev)

    for note in session.execute(select(Note).where(Note.revision_id == src_rev)).scalars():
        _clone_row(session, note, revision_id=dst_rev, attachment_id=remap(note.attachment_id))

    session.flush()