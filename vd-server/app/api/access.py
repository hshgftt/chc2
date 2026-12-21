"""二期路由：用户/成员授权/鉴权查询、提醒规则、通知中心、审计查询。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import get_actor, session_dep
from app.errors import ForbiddenError, NotFoundError
from app.models import Project, UserAccount
from app.schemas import MemberIn, ReminderIn, ReminderPatch
from app.services import audit as audit_svc
from app.services import authz
from app.services import notify as notify_svc
from app.views import scope_domains

router = APIRouter(tags=["权限与协作"])


# ------------------------------------------------------------------ 用户 / 成员
@router.get("/users")
def list_users(session: Session = Depends(session_dep)):
    return authz.list_users(session)


@router.get("/members")
def list_members(
    scope_type: str,
    scope_id: str,
    session: Session = Depends(session_dep),
):
    return authz.list_members(session, scope_type, scope_id)


@router.post("/members", status_code=201)
def add_member(
    payload: MemberIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """授权成员：需要该作用域的 owner（或管理员）。"""
    authz.require_manage(session, actor, payload.scope_type, payload.scope_id)
    row = authz.assign_member(
        session, actor, payload.scope_type, payload.scope_id, payload.user_id, payload.role, payload.domain_key
    )
    session.commit()
    return authz.member_out(session, row)


@router.delete("/members/{member_id}", status_code=204)
def remove_member(
    member_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    from app.models import ScopeMember

    row = session.get(ScopeMember, member_id)
    if row is None:
        raise NotFoundError("成员授权不存在")
    authz.require_manage(session, actor, row.scope_type, row.scope_id)
    authz.remove_member(session, actor, member_id)
    session.commit()


@router.get("/permissions")
def get_permissions(
    scope_type: str,
    scope_id: str,
    domains: str | None = Query(default=None, description="逗号分隔业务域；缺省取该作用域下全部业务域"),
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    domain_list = [d.strip() for d in domains.split(",") if d.strip()] if domains else scope_domains(scope_type)
    return authz.permissions(session, actor, scope_type, scope_id, domain_list)


# ------------------------------------------------------------------ 提醒规则
@router.get("/reminders")
def list_reminders(
    scope_type: str | None = None,
    scope_id: str | None = None,
    session: Session = Depends(session_dep),
):
    return notify_svc.list_reminders(session, scope_type, scope_id)


@router.post("/reminders", status_code=201)
def add_reminder(
    payload: ReminderIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    authz.require_manage(session, actor, payload.scope_type, payload.scope_id)
    row = notify_svc.create_reminder(
        session,
        actor,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        rule_type=payload.rule_type,
        target_key=payload.target_key,
        offset_days=payload.offset_days,
        channel=payload.channel,
        enabled=payload.enabled,
    )
    session.commit()
    return notify_svc.rule_out(row)


@router.put("/reminders/{reminder_id}")
def patch_reminder(
    reminder_id: str,
    payload: ReminderPatch,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    from app.models import ReminderRule

    row = session.get(ReminderRule, reminder_id)
    if row is None:
        raise NotFoundError("提醒规则不存在")
    authz.require_manage(session, actor, row.scope_type, row.scope_id)
    row2 = notify_svc.update_reminder(session, reminder_id, payload.model_dump(exclude_unset=True))
    session.commit()
    return notify_svc.rule_out(row2)


@router.delete("/reminders/{reminder_id}", status_code=204)
def remove_reminder(
    reminder_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    from app.models import ReminderRule

    row = session.get(ReminderRule, reminder_id)
    if row is None:
        raise NotFoundError("提醒规则不存在")
    authz.require_manage(session, actor, row.scope_type, row.scope_id)
    notify_svc.delete_reminder(session, reminder_id)
    session.commit()


@router.post("/reminders/scan")
def scan_reminders(
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """按启用的提醒规则扫一遍，命中即写入通知 outbox（去重）。生产由定时任务触发；这里只允许管理员手动触发。"""
    if not actor.is_admin:
        raise ForbiddenError("仅管理员可手动触发提醒扫描")
    result = notify_svc.scan_reminders(session)
    session.commit()
    return result


# ------------------------------------------------------------------ 通知中心
@router.get("/notifications")
def list_notifications(
    unread: bool = False,
    limit: int = 50,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    items = notify_svc.list_notifications(session, actor.id, unread=unread, limit=limit)
    return {"items": items, "unread": len(notify_svc.list_notifications(session, actor.id, unread=True, limit=200))}


@router.post("/notifications/{notification_id}/read")
def read_notification(
    notification_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    row = notify_svc.mark_read(session, actor.id, notification_id)
    session.commit()
    return notify_svc.notification_out(row)


@router.post("/notifications/read-all")
def read_all_notifications(
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    count = notify_svc.mark_all_read(session, actor.id)
    session.commit()
    return {"updated": count}


@router.post("/notifications/run-worker")
def run_notification_worker(
    limit: int = 50,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """投递 outbox 里待发/可重试的通知。生产环境应由定时任务调用；这里允许管理员手动触发。"""
    if not actor.is_admin:
        raise ForbiddenError("仅管理员可手动触发通知投递")
    result = notify_svc.run_worker(session, limit=limit)
    session.commit()
    return result


# ------------------------------------------------------------------ 审计
@router.get("/audit")
def list_audit(
    target_type: str | None = None,
    target_id: str | None = None,
    event_type: str | None = None,
    limit: int = 100,
    session: Session = Depends(session_dep),
):
    return {"items": audit_svc.list_events(session, target_type=target_type, target_id=target_id, event_type=event_type, limit=limit)}


@router.get("/revisions/{revision_id}/audit")
def list_revision_audit(revision_id: str, session: Session = Depends(session_dep)):
    return {"items": audit_svc.list_events(session, target_type="revision", target_id=revision_id, limit=200)}