"""值层：全系统唯一的一张指标值表。

一行值 = (版本, 行实例, 字段, 维度)。

衬套例子：前悬·单球头麦弗逊的「下摆臂前衬套」
    row      = structure_row(bushing|前悬架|单球头麦弗逊|DB_FB)
    field    = static_x / static_y / dynamic_tx ...
    dim      = project / vehicle:<id> / stage:s0
接口多一种衬套、多一个方向 → 多几行数据，表结构不动。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, new_id, utcnow


class MetricValue(Base):
    __tablename__ = "metric_value"
    __table_args__ = (
        UniqueConstraint("revision_id", "row_id", "field_key", "dim_key"),
        Index("ix_metric_value_scan", "revision_id", "row_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)  # project / sub_target
    row_id: Mapped[str] = mapped_column(ForeignKey("structure_row.id", ondelete="CASCADE"), nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)   # target / static_x / actual ...
    dim_key: Mapped[str] = mapped_column(String(128), nullable=False)    # project / vehicle:<id> / stage:s0 / bds

    value_form: Mapped[str] = mapped_column(String(16), default="plain", nullable=False)
    num_min: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    num_max: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    text_value: Mapped[str | None] = mapped_column(String(300))
    unit: Mapped[str | None] = mapped_column(String(32))
    updated_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class PageFormValue(Base):
    """通用表单值：一行 = (版本, 页面, 分组, 字段)。

    基本信息、设计原则、仿真方案这类"一张表单几行字"的页面没有指标行，
    硬给它们建表就会变成"按页面建表"。这里用 key-value 收口：
    字段清单在 views.py 里声明，加字段只改配方，不动表结构。
    """

    __tablename__ = "page_form_value"
    __table_args__ = (
        UniqueConstraint("revision_id", "page_key", "section_key", "field_key"),
        Index("ix_page_form_value_scan", "revision_id", "page_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    page_key: Mapped[str] = mapped_column(String(64), nullable=False)
    section_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    value_text: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class VehicleSource(Base):
    """目标定义里选的车型：基础车 / 核心竞品 / 市场竞品 / 其他竞品。

    选择是业务数据（有 revision、有权限），落库；列怎么排是视图常量的事。

    平台目标页也用这张表：平台级来源的 sub_project_id 为 NULL，
    一列数据服务两处，靠 revision 的 scope 区分归属。
    """

    __tablename__ = "vehicle_source"
    __table_args__ = (
        UniqueConstraint("revision_id", "sub_project_id", "role", "seq"),
        Index("ix_vehicle_source_lookup", "revision_id", "sub_project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str | None] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # base / core / market / other
    seq: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicle_ref.id", ondelete="SET NULL"))
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachment.id", ondelete="SET NULL"))


class VehiclePartChoice(Base):
    """车型配置选择：指一条结构行，不指字段。

    看板上的"减振器配置 / 弹簧配置 / 轮胎配置"这类格子，本质是
    "这台车用了平台里的哪个减振器 / 哪根弹簧 / 哪条轮胎"——即对
    structure_row 的引用。用 (module_key, row_id) 表达，接口以后多出
    一个部件模块（比如缓冲体、稳定杆衬套）不需要加列、加表。
    """

    __tablename__ = "vehicle_part_choice"
    __table_args__ = (
        UniqueConstraint("revision_id", "sub_project_id", "module_key", "row_id"),
        Index("ix_vehicle_part_choice_lookup", "revision_id", "sub_project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)   # damper / spring / tire / stabilizer ...
    row_id: Mapped[str] = mapped_column(ForeignKey("structure_row.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class PageNote(Base):
    """页面备注：目标定义备注、目标偏差原因、输入来源说明。

    按 (revision, page_key, panel_key) 挂，不绑死任何具体页面表。
    """

    __tablename__ = "page_note"
    __table_args__ = (Index("ix_page_note_lookup", "revision_id", "page_key", "note_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    page_key: Mapped[str] = mapped_column(String(64), nullable=False)
    panel_key: Mapped[str | None] = mapped_column(String(64))
    row_id: Mapped[str | None] = mapped_column(ForeignKey("structure_row.id", ondelete="CASCADE"))
    note_type: Mapped[str] = mapped_column(String(32), nullable=False)  # summary / deviation / source
    content: Mapped[str | None] = mapped_column(Text)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachment.id", ondelete="SET NULL"))