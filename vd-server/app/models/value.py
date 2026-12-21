"""值层（v2 一期 6 张表）：所有「随版本变」的业务数据只落这六张通用表。

- metric_value ：结构行 × 字段 × 维度的指标值（目标定义的主客观表、平台目标/零部件目标）
- form_value   ：逻辑域 × 键的「单值表单」（基本信息、开发策划 22 字段、整车参数、仿真方案…）
- form_row     ：逻辑域 × 行的「明细表单」（调校策划行、清单、节点、支撑文件…），行内容放 data JSON
- vehicle_source：车型来源（基础车/核心竞品/…），按版本归组
- note         ：备注（note_key 为逻辑域，row_key 指向具体行，默认 ''）
- vehicle_part_choice：车型配置选择（对 structure_row 的引用）

页面只是视图配方：加页面、加字段、加一张表 = 改配方或加结构行，不动表结构。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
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
        Index("ix_metric_value_dim", "revision_id", "dim_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    row_id: Mapped[str] = mapped_column(ForeignKey("structure_row.id", ondelete="CASCADE"), nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)   # target / static_x / actual / control_level ...
    dim_key: Mapped[str] = mapped_column(String(128), nullable=False)    # project / platform / vehicle:<id> / stage:s0 / bds

    value_form: Mapped[str] = mapped_column(String(16), default="plain", nullable=False)
    num_min: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    num_max: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    text_value: Mapped[str | None] = mapped_column(String(300))
    unit: Mapped[str | None] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class FormValue(Base):
    """单值表单：一行 = (版本, 逻辑域, 子键, 字段)。sub_key 空串表示域级单例，
    开发策划里 sub_key = sub_project.id（同一 revision 下多台车共用版本号）。"""

    __tablename__ = "form_value"
    __table_args__ = (
        UniqueConstraint("revision_id", "form_key", "sub_key", "field_key"),
        Index("ix_form_value_scan", "revision_id", "form_key", "sub_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    form_key: Mapped[str] = mapped_column(String(64), nullable=False)   # project.profile / planning.vehicle_param ...
    sub_key: Mapped[str] = mapped_column(String(36), default="", nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    value_text: Mapped[str | None] = mapped_column(Text)
    num_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class FormRow(Base):
    """明细表单：一行 = (版本, 逻辑域, 子键, row_key)，行内容整体放 data JSON。"""

    __tablename__ = "form_row"
    __table_args__ = (
        UniqueConstraint("revision_id", "form_key", "sub_key", "row_key"),
        Index("ix_form_row_scan", "revision_id", "form_key", "sub_key", "sort_no"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    form_key: Mapped[str] = mapped_column(String(64), nullable=False)
    sub_key: Mapped[str] = mapped_column(String(36), default="", nullable=False)
    row_key: Mapped[str] = mapped_column(String(64), nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class VehicleSource(Base):
    """目标定义 / 平台目标里选的参考车型：基础车 / 核心竞品 / 市场竞品 / 其他竞品。

    归属由 revision 的 scope 决定（平台版 vs 子项目版），不再冗余 sub_project_id。
    """

    __tablename__ = "vehicle_source"
    __table_args__ = (
        UniqueConstraint("revision_id", "role", "seq"),
        Index("ix_vehicle_source_lookup", "revision_id", "role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # base / base_other / core / market / other
    seq: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicle_ref.id", ondelete="SET NULL"))
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachment.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class VehiclePartChoice(Base):
    """车型配置选择：指一条结构行，不指字段（减振器 / 弹簧 / 轮胎 / 稳定杆…）。"""

    __tablename__ = "vehicle_part_choice"
    __table_args__ = (
        UniqueConstraint("revision_id", "sub_project_id", "module_key", "row_id"),
        Index("ix_vehicle_part_choice_lookup", "revision_id", "sub_project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    row_id: Mapped[str] = mapped_column(ForeignKey("structure_row.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class Note(Base):
    """备注：note_key 是逻辑域（如 target-definition.summary），row_key 指向具体行（默认空串）。"""

    __tablename__ = "note"
    __table_args__ = (
        UniqueConstraint("revision_id", "note_key", "row_key"),
        Index("ix_note_lookup", "revision_id", "note_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    note_key: Mapped[str] = mapped_column(String(64), nullable=False)
    row_key: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    content: Mapped[str | None] = mapped_column(Text)
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachment.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("user_account.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)