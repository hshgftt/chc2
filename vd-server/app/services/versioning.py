"""版本服务：草稿、升版、只读校验、内容克隆（v2 版本层）。

规则很硬：
- 每个 scope 同时只有一条 draft / pending_review（部分唯一索引保证）；
- 草稿第一次被写时从「最新已发布版」克隆，用户感觉不到"建草稿"这一步；
- published 版本任何写操作都返回 409，归档不可变由服务层强制；
- 不再存 superseded：同一 scope 下 rev_no 最大的 published 就是当前生效版；
- 目标定义引用开发策划：发布时冻结为 pinned；升版克隆时重置为 follow_latest，
  last_seen_revision_id 记下上次冻结/看到的上游版本（读取本身不写库）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, inspect as sa_inspect, select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import (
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
    """版本相关业务错误，路由层转 409。"""


class RevisionNotFound(RevisionError):
    pass


class RevisionLocked(RevisionError):
    pass


REF_FOLLOW_LATEST = "follow_latest"
REF_PINNED = "pinned"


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
    """revision 参数：None/'latest' 取最新已发布；'draft' 取草稿；'current' 草稿优先；否则按 id。"""
    if revision in (None, "", "latest"):
        return latest_published(session, scope_type, scope_id)
    if revision == "draft":
        return get_draft(session, scope_type, scope_id)
    if revision == "current":
        return get_draft(session, scope_type, scope_id) or latest_published(session, scope_type, scope_id)
    rev = session.get(Revision, revision)
    if rev is None or rev.scope_type != scope_type or rev.scope_id != scope_id:
        raise RevisionNotFound(f"版本不存在或不属于该作用域: {revision}")
    return rev


def require_draft(session: Session, scope_type: str, scope_id: str, revision: str | None = None) -> Revision:
    """写操作入口：只有草稿可写。"""
    rev = resolve_revision(session, scope_type, scope_id, revision or "current")
    if rev is None:
        rev = ensure_draft(session, scope_type, scope_id)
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
    draft = get_draft(session, scope_type, scope_id)
    if draft is not None:
        return draft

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
    if revision.status != C.REV_DRAFT:
        raise RevisionLocked("只有草稿可以升版")

    revision.status = C.REV_PUBLISHED
    revision.reason = reason
    revision.published_by = user_id
    revision.published_at = utcnow()
    session.flush()
    if revision.scope_type == C.SCOPE_SUB_PROJECT:
        _freeze_ref(session, revision)
    return revision


def _freeze_ref(session: Session, revision: Revision) -> None:
    """发布即冻结引用：follow_latest 的在发布这一刻解析成具体版本并钉住。"""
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


# ------------------------------------------------------------------ 克隆
def _clone_row(session: Session, obj, **overrides):
    mapper = sa_inspect(type(obj))
    fresh = type(obj)()
    for column in mapper.columns:
        key = column.key
        if key == "id":
            continue
        setattr(fresh, key, overrides.get(key, getattr(obj, key)))
    fresh.id = new_id()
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