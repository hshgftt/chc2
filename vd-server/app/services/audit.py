"""审计留痕服务：只追加，不改不删。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, UserAccount, new_id, utcnow


def log(
    session: Session,
    target_type: str,
    target_id: str,
    event_type: str,
    actor_id: str | None = None,
    payload: dict | None = None,
) -> AuditEvent:
    event = AuditEvent(
        id=new_id(),
        target_type=target_type,
        target_id=target_id,
        event_type=event_type,
        actor_id=actor_id,
        payload=payload or {},
        created_at=utcnow(),
    )
    session.add(event)
    return event


def list_events(
    session: Session,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    event_type: str | None = None,
    limit: int = 100,
) -> list[dict]:
    stmt = select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    if target_type:
        stmt = stmt.where(AuditEvent.target_type == target_type)
    if target_id:
        stmt = stmt.where(AuditEvent.target_id == target_id)
    if event_type:
        stmt = stmt.where(AuditEvent.event_type == event_type)
    events = list(session.execute(stmt.limit(max(1, min(limit, 500)))).scalars())
    actor_ids = {e.actor_id for e in events if e.actor_id}
    users = {
        u.id: u
        for u in session.execute(select(UserAccount).where(UserAccount.id.in_(actor_ids))).scalars()
    } if actor_ids else {}
    return [
        {
            "id": e.id,
            "target_type": e.target_type,
            "target_id": e.target_id,
            "event_type": e.event_type,
            "actor_id": e.actor_id,
            "actor_name": users[e.actor_id].name if e.actor_id in users else None,
            "payload": e.payload or {},
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in events
    ]