"""版本层（v2 一期：revision / revision_ref）。

- revision 是一等实体，所有值表靠 revision_id 归组；
- 同一 scope 同时只能有一条 draft / pending_review（部分唯一索引保证）；
- 不再存 superseded：当前生效版 = 同一 scope 下 rev_no 最大的 published，其余按 rev_no 视为历史版只读；
- 目标定义引用开发策划版本：revision_ref 是版本的一个属性，发布时冻结（pinned），
  升版克隆时重置为 follow_latest 并记下 last_seen（上次看到/冻结的那版），读取本身不写库。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, new_id, utcnow


class Revision(Base):
    __tablename__ = "revision"
    __table_args__ = (
        UniqueConstraint("scope_type", "scope_id", "rev_no"),
        # 同一 scope 只能有一条 draft / pending_review —— SQLite 与 PG 都支持部分索引
        Index(
            "uq_revision_one_draft",
            "scope_type",
            "scope_id",
            unique=True,
            sqlite_where=text("status IN ('draft','pending_review')"),
            postgresql_where=text("status IN ('draft','pending_review')"),
        ),
        Index("ix_revision_scope", "scope_type", "scope_id", "rev_no"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)  # platform / project / sub_project
    scope_id: Mapped[str] = mapped_column(String(36), nullable=False)    # platform.id / project.id / sub_project.id
    rev_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")  # draft / pending_review / published
    reason: Mapped[str | None] = mapped_column(Text)                     # 升版原因（唯一来源）
    based_on_revision_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("revision.id", ondelete="SET NULL")
    )
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    published_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime)


class RevisionRef(Base):
    """版本对上游作用域的引用（目标定义 → 开发策划）。

    mode = follow_latest：跟随上游最新已发布版，读取时现算；
    mode = pinned      ：钉住 ref_revision_id，发布时冻结（CHECK 保证 pinned ⇔ ref_revision_id 非空）。
    last_seen_revision_id 记下上次确认/冻结时解析到的版本，只做「上游已更新」提示，不参与解析。
    """

    __tablename__ = "revision_ref"
    __table_args__ = (
        UniqueConstraint("revision_id", "ref_scope_type", "ref_scope_id"),
        Index("ix_revision_ref_ref_revision", "ref_revision_id"),
        CheckConstraint(
            "(mode = 'pinned') = (ref_revision_id IS NOT NULL)",
            name="mode_matches_pin",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    ref_scope_type: Mapped[str] = mapped_column(String(16), nullable=False)   # project
    ref_scope_id: Mapped[str] = mapped_column(String(36), nullable=False)     # project.id
    ref_revision_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("revision.id", ondelete="RESTRICT")
    )
    mode: Mapped[str] = mapped_column(String(16), default="follow_latest", nullable=False)
    last_seen_revision_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("revision.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)