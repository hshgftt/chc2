"""提醒与通知服务（v2 二期）：outbox 写入 + worker 投递 + 规则扫描。

- 通知统一先落 notification（outbox），worker 再按 channel 投递，失败重试（默认 3 次）；
- inapp 渠道投递成功即 status=sent；email/im 未配置发送器时按 dry-run 记 sent 并在 payload 留痕；
- 提醒扫描按 reminder_rule 逐条命中：node_due（节点到期）/ approval_pending（审批超时）/ task_due（清单事项到期），
  同一 (用户, 事件, dedupe_key) 只通知一次。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.errors import BadRequestError, NotFoundError
from app.models import (
    Approval,
    FormRow,
    FormValue,
    Notification,
    Project,
    ReminderRule,
    Revision,
    SubProject,
    UserAccount,
    new_id,
    utcnow,
)

EVENT_APPROVAL_SUBMITTED = "approval.submitted"
EVENT_APPROVAL_APPROVED = "approval.approved"
EVENT_APPROVAL_REJECTED = "approval.rejected"
EVENT_APPROVAL_CANCELLED = "approval.cancelled"
EVENT_REMINDER = "reminder"

RULE_TYPES = ("node_due", "approval_pending", "task_due")
RULE_LABELS = {"node_due": "节点到期", "approval_pending": "审批超时", "task_due": "清单事项到期"}
CHANNELS = ("inapp", "email", "im")
NOTIFY_MAX_ATTEMPTS = 3


# ------------------------------------------------------------------ 基础
def enqueue(
    session: Session,
    *,
    user_id: str,
    scope_type: str,
    scope_id: str,
    event_type: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
    payload: dict | None = None,
    channel: str = "inapp",
) -> Notification:
    now = utcnow()
    # 站内信落库即可见，直接算「已送达」；email / im 才需要 outbox worker 投递
    is_inapp = channel == "inapp"
    row = Notification(
        id=new_id(),
        user_id=user_id,
        scope_type=scope_type,
        scope_id=scope_id,
        event_type=event_type,
        title=title,
        body=body,
        link=link,
        payload=payload or {},
        channel=channel,
        status="sent" if is_inapp else "pending",
        attempts=0,
        sent_at=now if is_inapp else None,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    return row


def _scope_suffix(revision: Revision) -> str:
    return f"{C.SCOPE_LABELS.get(revision.scope_type, revision.scope_type)} · {revision.scope_id}"


def notify_submitted(session: Session, revision: Revision, approval: Approval, actor: UserAccount | None) -> int:
    from app.services import authz

    recipients = [u for u in authz.approvers(session, revision.scope_type, revision.scope_id) if u.id != approval.submitted_by]
    who = actor.name if actor is not None else "—"
    reason = approval.reason or "（无）"
    count = 0
    for user in recipients:
        enqueue(
            session,
            user_id=user.id,
            scope_type=revision.scope_type,
            scope_id=revision.scope_id,
            event_type=EVENT_APPROVAL_SUBMITTED,
            title=f"{C.SCOPE_LABELS.get(revision.scope_type, revision.scope_type)} V{revision.rev_no} 待审批",
            body=f"{who} 提交了升版申请：{reason}",
            link=f"/approvals/{approval.id}",
            payload={
                "approval_id": approval.id,
                "revision_id": revision.id,
                "rev_no": revision.rev_no,
                "scope_label": _scope_suffix(revision),
            },
        )
        count += 1
    return count


def notify_decided(
    session: Session, revision: Revision, approval: Approval, approved: bool, actor: UserAccount | None
) -> int:
    if not approval.submitted_by:
        return 0
    who = actor.name if actor is not None else "—"
    label = C.SCOPE_LABELS.get(revision.scope_type, revision.scope_type)
    comment = approval.decision_comment or ""
    if approved:
        title = f"{label} V{revision.rev_no} 审批通过，已发布"
        body = f"{who} 审批通过。" + (f"意见：{comment}" if comment else "")
        event = EVENT_APPROVAL_APPROVED
    else:
        title = f"{label} V{revision.rev_no} 被驳回"
        body = f"{who} 驳回：" + (comment or "（无说明）")
        event = EVENT_APPROVAL_REJECTED
    enqueue(
        session,
        user_id=approval.submitted_by,
        scope_type=revision.scope_type,
        scope_id=revision.scope_id,
        event_type=event,
        title=title,
        body=body,
        link=f"/approvals/{approval.id}",
        payload={"approval_id": approval.id, "revision_id": revision.id, "rev_no": revision.rev_no},
    )
    return 1


def notify_cancelled(session: Session, revision: Revision, approval: Approval, actor: UserAccount | None) -> int:
    from app.services import authz

    recipients = [u for u in authz.approvers(session, revision.scope_type, revision.scope_id) if u.id != approval.submitted_by]
    who = actor.name if actor is not None else "—"
    for user in recipients:
        enqueue(
            session,
            user_id=user.id,
            scope_type=revision.scope_type,
            scope_id=revision.scope_id,
            event_type=EVENT_APPROVAL_CANCELLED,
            title=f"{C.SCOPE_LABELS.get(revision.scope_type, revision.scope_type)} V{revision.rev_no} 审批已撤销",
            body=f"{who} 撤销了提交",
            link=f"/approvals/{approval.id}",
            payload={"approval_id": approval.id, "revision_id": revision.id},
        )
    return len(recipients)


# ------------------------------------------------------------------ 投递
def deliver(session: Session, notification: Notification, sender=None, max_attempts: int = NOTIFY_MAX_ATTEMPTS) -> bool:
    """投递一条通知。sender 可注入（测试模拟失败）；缺省为 dry-run 成功。返回是否成功。"""
    notification.attempts = (notification.attempts or 0) + 1
    notification.updated_at = utcnow()
    try:
        if sender is not None:
            sender(notification)
        # inapp 与未配置 SMTP 的 email/im 都属于「落库即可见」的 dry-run
        notification.status = "sent"
        notification.sent_at = utcnow()
        notification.error = None
        return True
    except Exception as exc:  # noqa: BLE001 - outbox 需要记录任意投递失败
        notification.status = "failed"
        notification.error = str(exc)[:500]
        return False


def run_worker(
    session: Session,
    *,
    limit: int = 50,
    max_attempts: int = NOTIFY_MAX_ATTEMPTS,
    sender=None,
) -> dict:
    """把 pending / 可重试的 failed 通知投递出去；超过 max_attempts 的留在 failed 不再重试。"""
    rows = list(
        session.execute(
            select(Notification)
            .where(
                Notification.status.in_(("pending", "failed")),
                Notification.attempts < max_attempts,
            )
            .order_by(Notification.created_at, Notification.id)
            .limit(limit)
        ).scalars()
    )
    sent = failed = 0
    for row in rows:
        if deliver(session, row, sender=sender, max_attempts=max_attempts):
            sent += 1
        else:
            failed += 1
    session.flush()
    return {"processed": len(rows), "sent": sent, "failed": failed}


def notification_out(row: Notification, user_map: dict[str, UserAccount] | None = None) -> dict:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "event_type": row.event_type,
        "title": row.title,
        "body": row.body,
        "link": row.link,
        "payload": row.payload or {},
        "channel": row.channel,
        "status": row.status,
        "attempts": row.attempts,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_notifications(session: Session, user_id: str, *, unread: bool = False, limit: int = 50) -> list[dict]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None), Notification.status == "sent")
    stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(max(1, min(limit, 200)))
    return [notification_out(row) for row in session.execute(stmt).scalars()]


def mark_read(session: Session, user_id: str, notification_id: str) -> Notification:
    row = session.get(Notification, notification_id)
    if row is None or row.user_id != user_id:
        raise NotFoundError("通知不存在")
    if row.read_at is None:
        row.read_at = utcnow()
        row.updated_at = utcnow()
    return row


def mark_all_read(session: Session, user_id: str) -> int:
    rows = list(
        session.execute(
            select(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
        ).scalars()
    )
    now = utcnow()
    for row in rows:
        row.read_at = now
    session.flush()
    return len(rows)


# ------------------------------------------------------------------ 提醒规则
def rule_out(row: ReminderRule) -> dict:
    return {
        "id": row.id,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "rule_type": row.rule_type,
        "rule_label": RULE_LABELS.get(row.rule_type, row.rule_type),
        "target_key": row.target_key,
        "offset_days": row.offset_days,
        "channel": row.channel,
        "enabled": row.enabled,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_reminders(session: Session, scope_type: str | None = None, scope_id: str | None = None) -> list[dict]:
    stmt = select(ReminderRule).order_by(ReminderRule.created_at, ReminderRule.id)
    if scope_type:
        stmt = stmt.where(ReminderRule.scope_type == scope_type)
    if scope_id:
        stmt = stmt.where(ReminderRule.scope_id == scope_id)
    return [rule_out(row) for row in session.execute(stmt).scalars()]


def _validate_rule(scope_type: str, scope_id: str, rule_type: str, channel: str) -> None:
    if scope_type not in (C.SCOPE_PLATFORM, C.SCOPE_PROJECT, C.SCOPE_SUB_PROJECT):
        raise BadRequestError(f"未知作用域类型: {scope_type}")
    if rule_type not in RULE_TYPES:
        raise BadRequestError(f"rule_type 取值非法: {rule_type}")
    if channel not in CHANNELS:
        raise BadRequestError(f"channel 取值非法: {channel}")


def create_reminder(
    session: Session,
    actor: UserAccount,
    *,
    scope_type: str,
    scope_id: str,
    rule_type: str,
    target_key: str = "",
    offset_days: int = 0,
    channel: str = "inapp",
    enabled: bool = True,
) -> ReminderRule:
    _validate_rule(scope_type, scope_id, rule_type, channel)
    existing = session.execute(
        select(ReminderRule).where(
            ReminderRule.scope_type == scope_type,
            ReminderRule.scope_id == scope_id,
            ReminderRule.rule_type == rule_type,
            ReminderRule.target_key == (target_key or ""),
            ReminderRule.offset_days == offset_days,
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.channel = channel
        existing.enabled = enabled
        return existing
    row = ReminderRule(
        id=new_id(),
        scope_type=scope_type,
        scope_id=scope_id,
        rule_type=rule_type,
        target_key=target_key or "",
        offset_days=offset_days,
        channel=channel,
        enabled=enabled,
        created_by=actor.id if actor else None,
        created_at=utcnow(),
    )
    session.add(row)
    session.flush()
    return row


def update_reminder(session: Session, reminder_id: str, patch: dict) -> ReminderRule:
    row = session.get(ReminderRule, reminder_id)
    if row is None:
        raise NotFoundError("提醒规则不存在")
    if "rule_type" in patch and patch["rule_type"] is not None:
        if patch["rule_type"] not in RULE_TYPES:
            raise BadRequestError("rule_type 取值非法")
        row.rule_type = patch["rule_type"]
    if "channel" in patch and patch["channel"] is not None:
        if patch["channel"] not in CHANNELS:
            raise BadRequestError("channel 取值非法")
        row.channel = patch["channel"]
    if "target_key" in patch and patch["target_key"] is not None:
        row.target_key = patch["target_key"]
    if "offset_days" in patch and patch["offset_days"] is not None:
        row.offset_days = int(patch["offset_days"])
    if "enabled" in patch and patch["enabled"] is not None:
        row.enabled = bool(patch["enabled"])
    session.flush()
    return row


def delete_reminder(session: Session, reminder_id: str) -> None:
    row = session.get(ReminderRule, reminder_id)
    if row is None:
        raise NotFoundError("提醒规则不存在")
    session.delete(row)
    session.flush()


def _dedupe_key(event_type: str, key: str) -> str:
    return f"{event_type}:{key}"


def _already_notified(session: Session, user_id: str, dedupe_key: str) -> bool:
    rows = session.execute(
        select(Notification).where(Notification.user_id == user_id, Notification.event_type == EVENT_REMINDER)
    ).scalars()
    for row in rows:
        if (row.payload or {}).get("dedupe_key") == dedupe_key:
            return True
    return False


def _scope_owner_ids(session: Session, scope_type: str, scope_id: str) -> list[str]:
    from app.services import authz

    return [u.id for u in authz.scope_owners(session, scope_type, scope_id)]


def _scope_status(session: Session, scope_type: str, scope_id: str) -> dict:
    clauses = [
        (Revision.scope_type == scope_type) & (Revision.scope_id == scope_id)
    ]
    revs = list(
        session.execute(
            select(Revision).where(*clauses).order_by(Revision.rev_no.desc())
        ).scalars()
    )
    return {
        "working": next((r for r in revs if r.status in (C.REV_DRAFT, C.REV_PENDING_REVIEW)), None),
        "published": next((r for r in revs if r.status == C.REV_PUBLISHED), None),
    }


def _node_due_hits(session: Session, rule: ReminderRule, today: date) -> list[dict]:
    """返回 [{target, deadline, dedupe_key}]。"""
    limit_date = today + timedelta(days=int(rule.offset_days or 0))
    hits: list[dict] = []
    if rule.scope_type == C.SCOPE_PROJECT:
        project = session.get(Project, rule.scope_id)
        if project is None:
            return []
        revs = _scope_status(session, C.SCOPE_PROJECT, project.id)
        rev = revs["working"] or revs["published"]
        if rev is None:
            return []
        rows = session.execute(
            select(FormRow).where(
                FormRow.revision_id == rev.id, FormRow.form_key == C.DOMAIN_MILESTONE
            )
        ).scalars()
        for row in rows:
            data = row.data or {}
            for code, entry in data.items():
                if not isinstance(entry, dict) or entry.get("state") != "date":
                    continue
                raw = entry.get("date_value")
                if not raw:
                    continue
                if rule.target_key and rule.target_key != code:
                    continue
                try:
                    deadline = date.fromisoformat(str(raw)[:10])
                except ValueError:
                    continue
                if deadline <= limit_date:
                    hits.append(
                        {
                            "target": code,
                            "deadline": deadline.isoformat(),
                            "dedupe_key": _dedupe_key("node_due", f"{project.id}:{code}:{deadline.isoformat()}"),
                        }
                    )
    elif rule.scope_type == C.SCOPE_PLATFORM:
        revs = _scope_status(session, C.SCOPE_PLATFORM, rule.scope_id)
        rev = revs["working"] or revs["published"]
        if rev is None:
            return []
        forms = session.execute(
            select(FormValue).where(
                FormValue.revision_id == rev.id,
                FormValue.form_key == "platform.basic",
                FormValue.sub_key == "",
            )
        ).scalars()
        for form in forms:
            if rule.target_key and rule.target_key != form.field_key:
                continue
            try:
                deadline = date.fromisoformat(str(form.value_text or "")[:10])
            except ValueError:
                continue
            if deadline <= limit_date:
                hits.append(
                    {
                        "target": form.field_key,
                        "deadline": deadline.isoformat(),
                        "dedupe_key": _dedupe_key("node_due", f"{rule.scope_id}:{form.field_key}:{deadline.isoformat()}"),
                    }
                )
    return hits


def _task_due_hits(session: Session, rule: ReminderRule, today: date) -> list[dict]:
    limit_date = today + timedelta(days=int(rule.offset_days or 0))
    if rule.scope_type != C.SCOPE_PROJECT:
        return []
    revs = _scope_status(session, C.SCOPE_PROJECT, rule.scope_id)
    rev = revs["working"] or revs["published"]
    if rev is None:
        return []
    hits: list[dict] = []
    rows = session.execute(
        select(FormRow).where(FormRow.revision_id == rev.id, FormRow.form_key == C.DOMAIN_CHECKLIST)
    ).scalars()
    for row in rows:
        items = (row.data or {}).get("items") or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            code = item.get("item_code") or item.get("code") or ""
            if rule.target_key and rule.target_key not in (code, row.row_key):
                continue
            raw = item.get("due_date")
            if not raw:
                continue
            try:
                deadline = date.fromisoformat(str(raw)[:10])
            except ValueError:
                continue
            if deadline <= limit_date and item.get("state") not in ("done",):
                hits.append(
                    {
                        "target": code or row.row_key,
                        "deadline": deadline.isoformat(),
                        "dedupe_key": _dedupe_key("task_due", f"{rule.scope_id}:{row.row_key}:{code}:{deadline.isoformat()}"),
                    }
                )
    return hits


def _approval_pending_hits(session: Session, rule: ReminderRule, today: date) -> list[dict]:
    rows = session.execute(
        select(Approval).where(Approval.status == "pending")
    ).scalars()
    hits: list[dict] = []
    for approval in rows:
        rev = session.get(Revision, approval.revision_id)
        if rev is None:
            continue
        if rev.scope_type != rule.scope_type or rev.scope_id != rule.scope_id:
            continue
        submitted_day = approval.submitted_at.date() if approval.submitted_at else today
        if (today - submitted_day).days >= int(rule.offset_days or 0):
            hits.append(
                {
                    "target": f"approval:{approval.id}",
                    "deadline": submitted_day.isoformat(),
                    "dedupe_key": _dedupe_key("approval_pending", f"{approval.id}:{rule.offset_days}"),
                    "approval_id": approval.id,
                    "revision_id": rev.id,
                }
            )
    return hits


def scan_reminders(session: Session, today: date | None = None) -> dict:
    """按启用的提醒规则扫一遍，命中的生成 outbox 通知（去重）。"""
    today = today or date.today()
    rules = list(session.execute(select(ReminderRule).where(ReminderRule.enabled.is_(True))).scalars())
    created = 0
    hits_total = 0
    details: list[dict] = []
    for rule in rules:
        if rule.rule_type == "node_due":
            hits = _node_due_hits(session, rule, today)
        elif rule.rule_type == "task_due":
            hits = _task_due_hits(session, rule, today)
        else:
            hits = _approval_pending_hits(session, rule, today)
        hits_total += len(hits)
        if not hits:
            continue
        from app.services import authz

        if rule.rule_type == "approval_pending":
            recipients = [u for u in authz.approvers(session, rule.scope_type, rule.scope_id)]
        else:
            recipients = authz.scope_owners(session, rule.scope_type, rule.scope_id)
        for hit in hits:
            for user in recipients:
                if rule.rule_type == "approval_pending":
                    approval = session.get(Approval, hit.get("approval_id")) if hit.get("approval_id") else None
                    if approval is not None and approval.submitted_by == user.id:
                        continue
                if _already_notified(session, user.id, hit["dedupe_key"]):
                    continue
                enqueue(
                    session,
                    user_id=user.id,
                    scope_type=rule.scope_type,
                    scope_id=rule.scope_id,
                    event_type=EVENT_REMINDER,
                    title=f"提醒：{RULE_LABELS.get(rule.rule_type, rule.rule_type)} · {hit['target']}",
                    body=f"截止/到期：{hit['deadline']}",
                    link=hit.get("approval_id") and f"/approvals/{hit['approval_id']}" or None,
                    payload={
                        "dedupe_key": hit["dedupe_key"],
                        "rule_id": rule.id,
                        "rule_type": rule.rule_type,
                        "target_key": hit["target"],
                        "deadline": hit["deadline"],
                    },
                    channel=rule.channel,
                )
                created += 1
        details.append({"rule_id": rule.id, "rule_type": rule.rule_type, "hits": len(hits)})
    session.flush()
    return {"rules": len(rules), "hits": hits_total, "created": created, "details": details}