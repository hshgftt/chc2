"""权限与审批（v2 二期）：成员授权 scope_member + 审批单 approval。

- 授权按 (scope_type, scope_id, user_id, role, domain_key) 唯一；
- domain_key = '' 表示整条 scope 轨；非空表示只授权某个业务域（如 platform.basic）；
- 管理员（user_account.is_admin）旁路所有权限检查，但审批仍不能自审。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, new_id, utcnow


class ScopeMember(Base):
    __tablename__ = "scope_member"
    __table_args__ = (
        UniqueConstraint("scope_type", "scope_id", "user_id", "role", "domain_key", name="uq_scope_member"),
        CheckConstraint("role IN ('owner','editor','approver','viewer')", name="scope_member_role"),
        Index("ix_scope_member_lookup", "scope_type", "scope_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)  # platform / project / sub_project
    scope_id: Mapped[str] = mapped_column(String(36), nullable=False)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # owner / editor / approver / viewer
    domain_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Approval(Base):
    __tablename__ = "approval"
    __table_args__ = (
        Index("ix_approval_revision", "revision_id", "status"),
        Index("ix_approval_status", "status"),
        CheckConstraint(
            "status IN ('pending','approved','rejected','cancelled')", name="approval_status"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    submitted_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("user_account.id", ondelete="SET NULL")
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    decided_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("user_account.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    decision_comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)