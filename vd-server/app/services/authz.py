"""权限服务（v2 二期）：scope_member 授权 + 统一鉴权入口。

角色：
- owner    ：作用域负责人，可授权、编辑、提交、审批
- editor   ：可编辑、提交
- approver ：可审批（不能审批自己提交的）
- viewer   ：只读

domain_key = '' 表示整条 scope 轨；非空表示只授权某个业务域（如 platform.basic）。
子项目版本轨继承所属项目与项目的平台的授权；项目版本轨继承所属平台的授权。
管理员（user_account.is_admin）旁路所有权限检查，但审批仍不能自审。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models import Platform, Project, ScopeMember, SubProject, UserAccount, new_id, utcnow
from app.services import audit as audit_svc

ROLE_OWNER = "owner"
ROLE_EDITOR = "editor"
ROLE_APPROVER = "approver"
ROLE_VIEWER = "viewer"
ROLES = (ROLE_OWNER, ROLE_EDITOR, ROLE_APPROVER, ROLE_VIEWER)
ROLE_LABELS = {
    ROLE_OWNER: "负责人",
    ROLE_EDITOR: "编辑",
    ROLE_APPROVER: "审批人",
    ROLE_VIEWER: "只读",
}

ACTION_VIEW = "view"
ACTION_EDIT = "edit"
ACTION_SUBMIT = "submit"
ACTION_APPROVE = "approve"
ACTION_MANAGE = "manage"

_ACTION_ROLES: dict[str, set[str]] = {
    ACTION_VIEW: {ROLE_OWNER, ROLE_EDITOR, ROLE_APPROVER, ROLE_VIEWER},
    ACTION_EDIT: {ROLE_OWNER, ROLE_EDITOR},
    ACTION_SUBMIT: {ROLE_OWNER, ROLE_EDITOR},
    ACTION_APPROVE: {ROLE_OWNER, ROLE_APPROVER},
    ACTION_MANAGE: {ROLE_OWNER},
}

VALID_SCOPE_TYPES = (C.SCOPE_PLATFORM, C.SCOPE_PROJECT, C.SCOPE_SUB_PROJECT)


# ------------------------------------------------------------------ 作用域链
def scope_chain(session: Session, scope_type: str, scope_id: str) -> list[tuple[str, str]]:
    """从当前作用域往上找可继承授权的作用域：sub_project → project → platform。"""
    chain: list[tuple[str, str]] = [(scope_type, scope_id)]
    if scope_type == C.SCOPE_SUB_PROJECT:
        sub = session.get(SubProject, scope_id)
        if sub is not None:
            chain.append((C.SCOPE_PROJECT, sub.project_id))
            if sub.platform_id:
                chain.append((C.SCOPE_PLATFORM, sub.platform_id))
            else:
                project = session.get(Project, sub.project_id)
                if project is not None and project.platform_id:
                    chain.append((C.SCOPE_PLATFORM, project.platform_id))
    elif scope_type == C.SCOPE_PROJECT:
        project = session.get(Project, scope_id)
        if project is not None and project.platform_id:
            chain.append((C.SCOPE_PLATFORM, project.platform_id))
    return chain


def _member_rows(session: Session, user_id: str, chain: list[tuple[str, str]]) -> list[ScopeMember]:
    clauses = [
        (ScopeMember.scope_type == scope_type) & (ScopeMember.scope_id == scope_id)
        for scope_type, scope_id in chain
    ]
    if not clauses:
        return []
    stmt = select(ScopeMember).where(ScopeMember.user_id == user_id)
    from sqlalchemy import or_

    stmt = stmt.where(or_(*clauses))
    return list(session.execute(stmt).scalars())


def roles_for(
    session: Session,
    user: UserAccount,
    scope_type: str,
    scope_id: str,
    domains: list[str] | None = None,
) -> set[str]:
    """用户在作用域上的角色集合。domains=None 只看整条轨（domain_key=''）；
    给了 domains 则「整条轨授权」或「其中任一业务域授权」都算。"""
    chain = scope_chain(session, scope_type, scope_id)
    allowed_domains = set(domains or [])
    roles: set[str] = set()
    for row in _member_rows(session, user.id, chain):
        if row.domain_key == "" or row.domain_key in allowed_domains:
            roles.add(row.role)
    return roles


def can(
    session: Session,
    user: UserAccount,
    scope_type: str,
    scope_id: str,
    action: str,
    domains: list[str] | None = None,
) -> bool:
    if user is None or not getattr(user, "is_admin", False):
        roles = roles_for(session, user, scope_type, scope_id, domains) if user is not None else set()
    else:
        roles = {ROLE_OWNER}
    return bool(roles & _ACTION_ROLES[action])


def require(
    session: Session,
    user: UserAccount,
    scope_type: str,
    scope_id: str,
    action: str,
    domains: list[str] | None = None,
) -> None:
    if not can(session, user, scope_type, scope_id, action, domains):
        role_hint = "/".join(sorted(_ACTION_ROLES[action]))
        raise ForbiddenError(f"没有该操作权限（需要 {role_hint}）", code="FORBIDDEN")


def require_edit(session: Session, user: UserAccount, scope_type: str, scope_id: str, domains: list[str] | None = None) -> None:
    require(session, user, scope_type, scope_id, ACTION_EDIT, domains)


def require_approve(session: Session, user: UserAccount, scope_type: str, scope_id: str, domains: list[str] | None = None) -> None:
    require(session, user, scope_type, scope_id, ACTION_APPROVE, domains)


def require_manage(session: Session, user: UserAccount, scope_type: str, scope_id: str) -> None:
    require(session, user, scope_type, scope_id, ACTION_MANAGE)


def page_domains(page_key: str) -> list[str]:
    """页面配方声明的业务域；页面不挂业务域（占位页）时不给编辑权。"""
    from app.views import get_view

    return list(get_view(page_key).get("domains") or [])


def require_page_edit(session: Session, user: UserAccount, scope_type: str, scope_id: str, page_key: str) -> None:
    require_edit(session, user, scope_type, scope_id, page_domains(page_key))


def permissions(
    session: Session,
    user: UserAccount,
    scope_type: str,
    scope_id: str,
    domains: list[str] | None = None,
) -> dict:
    is_admin = bool(getattr(user, "is_admin", False))
    roles = roles_for(session, user, scope_type, scope_id, domains)
    if is_admin:
        roles = roles | {ROLE_OWNER}

    def _ok(action: str) -> bool:
        return is_admin or bool(roles & _ACTION_ROLES[action])

    return {
        "user_id": user.id,
        "employee_no": user.employee_no,
        "name": user.name,
        "is_admin": is_admin,
        "roles": sorted(roles),
        "role_labels": [ROLE_LABELS[r] for r in sorted(roles) if r in ROLE_LABELS],
        "can_view": _ok(ACTION_VIEW),
        "can_edit": _ok(ACTION_EDIT),
        "can_submit": _ok(ACTION_SUBMIT),
        "can_approve": _ok(ACTION_APPROVE),
        "can_manage": _ok(ACTION_MANAGE),
    }


# ------------------------------------------------------------------ 成员管理
def _scope_exists(session: Session, scope_type: str, scope_id: str) -> None:
    if scope_type not in VALID_SCOPE_TYPES:
        raise BadRequestError(f"未知作用域类型: {scope_type}")
    model = {
        C.SCOPE_PLATFORM: Platform,
        C.SCOPE_PROJECT: Project,
        C.SCOPE_SUB_PROJECT: SubProject,
    }[scope_type]
    if session.get(model, scope_id) is None:
        raise NotFoundError(f"{C.SCOPE_LABELS.get(scope_type, scope_type)}不存在")


def member_out(session: Session, row: ScopeMember) -> dict:
    user = session.get(UserAccount, row.user_id)
    return {
        "id": row.id,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "user_id": row.user_id,
        "user_name": user.name if user else None,
        "employee_no": user.employee_no if user else None,
        "email": user.email if user else None,
        "role": row.role,
        "role_label": ROLE_LABELS.get(row.role, row.role),
        "domain_key": row.domain_key,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_members(session: Session, scope_type: str, scope_id: str) -> list[dict]:
    rows = session.execute(
        select(ScopeMember)
        .where(ScopeMember.scope_type == scope_type, ScopeMember.scope_id == scope_id)
        .order_by(ScopeMember.created_at, ScopeMember.id)
    ).scalars()
    return [member_out(session, row) for row in rows]


def assign_member(
    session: Session,
    actor: UserAccount,
    scope_type: str,
    scope_id: str,
    user_id: str,
    role: str,
    domain_key: str = "",
) -> ScopeMember:
    _scope_exists(session, scope_type, scope_id)
    if role not in ROLES:
        raise BadRequestError(f"role 取值非法: {role}")
    target = session.get(UserAccount, user_id)
    if target is None:
        raise NotFoundError("用户不存在")
    domain_key = (domain_key or "").strip()
    existing = session.execute(
        select(ScopeMember).where(
            ScopeMember.scope_type == scope_type,
            ScopeMember.scope_id == scope_id,
            ScopeMember.user_id == user_id,
            ScopeMember.role == role,
            ScopeMember.domain_key == domain_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    row = ScopeMember(
        id=new_id(),
        scope_type=scope_type,
        scope_id=scope_id,
        user_id=user_id,
        role=role,
        domain_key=domain_key,
        created_by=actor.id if actor else None,
        created_at=utcnow(),
    )
    session.add(row)
    session.flush()
    audit_svc.log(
        session,
        "scope_member",
        row.id,
        "member.assigned",
        actor.id if actor else None,
        {"scope_type": scope_type, "scope_id": scope_id, "user_id": user_id, "role": role, "domain_key": domain_key},
    )
    return row


def remove_member(session: Session, actor: UserAccount, member_id: str) -> None:
    row = session.get(ScopeMember, member_id)
    if row is None:
        raise NotFoundError("成员授权不存在")
    snapshot = {
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "user_id": row.user_id,
        "role": row.role,
        "domain_key": row.domain_key,
    }
    session.delete(row)
    session.flush()
    audit_svc.log(session, "scope_member", member_id, "member.removed", actor.id if actor else None, snapshot)


def ensure_owner(session: Session, scope_type: str, scope_id: str, user_id: str) -> ScopeMember:
    """新建项目时把创建人设为项目 owner；已存在 owner 授权则复用。"""
    existing = session.execute(
        select(ScopeMember).where(
            ScopeMember.scope_type == scope_type,
            ScopeMember.scope_id == scope_id,
            ScopeMember.user_id == user_id,
            ScopeMember.role == ROLE_OWNER,
            ScopeMember.domain_key == "",
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    row = ScopeMember(
        id=new_id(),
        scope_type=scope_type,
        scope_id=scope_id,
        user_id=user_id,
        role=ROLE_OWNER,
        domain_key="",
        created_by=user_id,
        created_at=utcnow(),
    )
    session.add(row)
    session.flush()
    return row


def list_users(session: Session) -> list[dict]:
    rows = session.execute(select(UserAccount).order_by(UserAccount.employee_no)).scalars()
    return [
        {
            "id": u.id,
            "employee_no": u.employee_no,
            "name": u.name,
            "email": u.email,
            "is_admin": u.is_admin,
            "status": u.status,
        }
        for u in rows
    ]


def approvers(session: Session, scope_type: str, scope_id: str, domain_key: str = "") -> list[UserAccount]:
    """作用域链上可审批的人（owner/approver）+ 所有管理员，去重。"""
    chain = scope_chain(session, scope_type, scope_id)
    from sqlalchemy import or_

    clauses = [
        (ScopeMember.scope_type == st_) & (ScopeMember.scope_id == sid) for st_, sid in chain
    ]
    user_ids: set[str] = set()
    if clauses:
        for row in session.execute(
            select(ScopeMember).where(
                or_(*clauses),
                ScopeMember.role.in_((ROLE_OWNER, ROLE_APPROVER)),
                ScopeMember.domain_key.in_(("", domain_key)),
            )
        ).scalars():
            user_ids.add(row.user_id)
    for admin in session.execute(select(UserAccount).where(UserAccount.is_admin.is_(True))).scalars():
        user_ids.add(admin.id)
    if not user_ids:
        return []
    return list(
        session.execute(
            select(UserAccount).where(UserAccount.id.in_(user_ids), UserAccount.status == "active")
        ).scalars()
    )


def scope_owners(session: Session, scope_type: str, scope_id: str) -> list[UserAccount]:
    """提醒通知的默认接收人：作用域 owner，没有则取管理员。"""
    chain = scope_chain(session, scope_type, scope_id)
    from sqlalchemy import or_

    clauses = [
        (ScopeMember.scope_type == st_) & (ScopeMember.scope_id == sid) for st_, sid in chain
    ]
    user_ids: set[str] = set()
    if clauses:
        for row in session.execute(
            select(ScopeMember).where(or_(*clauses), ScopeMember.role == ROLE_OWNER, ScopeMember.domain_key == "")
        ).scalars():
            user_ids.add(row.user_id)
    if not user_ids:
        for admin in session.execute(select(UserAccount).where(UserAccount.is_admin.is_(True))).scalars():
            user_ids.add(admin.id)
    if not user_ids:
        return []
    return list(
        session.execute(
            select(UserAccount).where(UserAccount.id.in_(user_ids), UserAccount.status == "active")
        ).scalars()
    )