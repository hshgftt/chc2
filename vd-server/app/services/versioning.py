"""版本服务：草稿、升版、只读校验、内容克隆。

规则很硬：
- 每个 scope 同时只有一条 draft；
- draft 第一次被写时从「最新已发布版」克隆，用户感觉不到"建草稿"这一步；
- published 版本任何写操作都返回 409，归档不可变由服务层强制（PG 可再加触发器）。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, inspect as sa_inspect, select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import (
    Checklist,
    ChecklistItem,
    MetricValue,
    MilestoneItem,
    MilestonePlan,
    PageFormValue,
    PageNote,
    PerfImprovement,
    ProjectFile,
    ProjectProfile,
    Revision,
    RevisionRefPin,
    SubProjectProfile,
    TuningPlan,
    TuningPlanDamper,
    TuningPlanSpringStabilizer,
    TuningPlanSteering,
    TuningPlanTire,
    VehicleParam,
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
        if scope_type == C.SCOPE_PROJECT:
            _clone_project_scope(session, base.id, draft.id)
        elif scope_type in (C.SCOPE_SUB_TARGET, C.SCOPE_PLATFORM):
            _clone_page_scope(session, base.id, draft.id)
        pin = session.get(RevisionRefPin, base.id)
        if pin is not None:
            session.merge(
                RevisionRefPin(
                    revision_id=draft.id,
                    ref_scope_type=pin.ref_scope_type,
                    ref_scope_id=pin.ref_scope_id,
                    ref_revision_id=pin.ref_revision_id,
                )
            )
    return draft


def publish(
    session: Session,
    revision: Revision,
    reason: str | None,
    user_id: str | None,
) -> Revision:
    if revision.status != C.REV_DRAFT:
        raise RevisionLocked("只有草稿可以升版")

    previous = latest_published(session, revision.scope_type, revision.scope_id)
    if previous is not None:
        previous.status = C.REV_SUPERSEDED

    revision.status = C.REV_PUBLISHED
    revision.reason = reason
    revision.published_by = user_id
    revision.published_at = datetime.now(timezone.utc)
    session.flush()
    return revision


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


def _clone_project_scope(session: Session, src_rev: str, dst_rev: str) -> None:
    # 项目级内容
    profile = session.execute(
        select(ProjectProfile).where(ProjectProfile.revision_id == src_rev)
    ).scalar_one_or_none()
    if profile is not None:
        new_profile = _clone_row(session, profile, revision_id=dst_rev)
        session.flush()
        for imp in session.execute(
            select(PerfImprovement).where(PerfImprovement.profile_id == profile.id)
        ).scalars():
            _clone_row(session, imp, profile_id=new_profile.id)

    for row in session.execute(select(SubProjectProfile).where(SubProjectProfile.revision_id == src_rev)).scalars():
        _clone_row(session, row, revision_id=dst_rev)

    for row in session.execute(select(VehicleParam).where(VehicleParam.revision_id == src_rev)).scalars():
        _clone_row(session, row, revision_id=dst_rev)

    for row in session.execute(
        select(VehiclePartChoice).where(VehiclePartChoice.revision_id == src_rev)
    ).scalars():
        _clone_row(session, row, revision_id=dst_rev)

    for row in session.execute(select(ProjectFile).where(ProjectFile.revision_id == src_rev)).scalars():
        _clone_row(session, row, revision_id=dst_rev)

    for plan in session.execute(select(TuningPlan).where(TuningPlan.revision_id == src_rev)).scalars():
        new_plan = _clone_row(session, plan, revision_id=dst_rev)
        session.flush()
        for detail_model in (
            TuningPlanDamper,
            TuningPlanSpringStabilizer,
            TuningPlanTire,
            TuningPlanSteering,
        ):
            detail = session.get(detail_model, plan.id)
            if detail is not None:
                _clone_row(session, detail, plan_id=new_plan.id)

    for checklist in session.execute(select(Checklist).where(Checklist.revision_id == src_rev)).scalars():
        new_checklist = _clone_row(session, checklist, revision_id=dst_rev)
        session.flush()
        for item in session.execute(
            select(ChecklistItem).where(ChecklistItem.checklist_id == checklist.id)
        ).scalars():
            _clone_row(session, item, checklist_id=new_checklist.id)

    for plan in session.execute(select(MilestonePlan).where(MilestonePlan.revision_id == src_rev)).scalars():
        new_plan = _clone_row(session, plan, revision_id=dst_rev)
        session.flush()
        for item in session.execute(select(MilestoneItem).where(MilestoneItem.plan_id == plan.id)).scalars():
            _clone_row(session, item, plan_id=new_plan.id)


def _clone_page_scope(session: Session, src_rev: str, dst_rev: str) -> None:
    """页面型版本轨（目标定义 / 平台开发）：值表 + 车型来源 + 表单值 + 页面备注。

    平台开发一条版本轨覆盖 8 个页面，所以这里按 revision 全量复制，
    不做页面白名单——页面归属由 page_key 自己带着，不靠复制规则。
    """
    for value in session.execute(select(MetricValue).where(MetricValue.revision_id == src_rev)).scalars():
        _clone_row(session, value, revision_id=dst_rev)

    for source in session.execute(select(VehicleSource).where(VehicleSource.revision_id == src_rev)).scalars():
        _clone_row(session, source, revision_id=dst_rev)

    for form in session.execute(select(PageFormValue).where(PageFormValue.revision_id == src_rev)).scalars():
        _clone_row(session, form, revision_id=dst_rev)

    for note in session.execute(select(PageNote).where(PageNote.revision_id == src_rev)).scalars():
        _clone_row(session, note, revision_id=dst_rev)