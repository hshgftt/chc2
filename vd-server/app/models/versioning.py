"""版本层。

替代原系统的「活跃表 + 历史快照表互斥 + 前端字段白名单」三件套：

- revision 是一等实体，所有业务表靠 revision_id 归组，没有"当前表/快照表"之分；
- published 版本不可变，draft 只有一条（部分唯一索引保证）；
- 页面归属由"表属于哪个 scope"决定，不再需要 varchar 白名单和前端 predicate。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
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
        # 同一 scope 只能有一条 draft —— SQLite 与 PG 都支持部分索引
        Index(
            "uq_revision_one_draft",
            "scope_type",
            "scope_id",
            unique=True,
            sqlite_where=text("status = 'draft'"),
            postgresql_where=text("status = 'draft'"),
        ),
        Index("ix_revision_scope", "scope_type", "scope_id", "rev_no"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)  # project / sub_target
    scope_id: Mapped[str] = mapped_column(String(36), nullable=False)    # project.id / sub_project.id
    rev_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    reason: Mapped[str | None] = mapped_column(Text)                     # 升版原因
    based_on_revision_id: Mapped[str | None] = mapped_column(String(36))
    created_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    published_by: Mapped[str | None] = mapped_column(String(36))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RevisionRefPin(Base):
    """目标定义版本钉住的上游开发策划版本。

    原系统把它做成一张"跨用户共享的设置表 + 按本页版本独立记忆"，导致切版时要
    "套用该版本记住的引用版"。这里直接挂到 revision 上：引用是版本的一个属性，
    发布后随版本冻结，读历史版天然拿到当时的引用版。
    """

    __tablename__ = "revision_ref_pin"

    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), primary_key=True)
    ref_scope_type: Mapped[str] = mapped_column(String(16), nullable=False)   # project
    ref_scope_id: Mapped[str] = mapped_column(String(36), nullable=False)     # project.id
    ref_revision_id: Mapped[str] = mapped_column(String(36), nullable=False)  # 钉住的 revision.id