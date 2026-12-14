"""结构层：外部表格结构的镜像。

这一层只回答三个问题：有哪些行、每行有哪些字段、字段怎么显示。
它不解释业务 —— 悬架、衬套、硬点、弹簧都只是 module_key 不同的行集合。

三个来源共用一个模型：
1. 平台结构接口（catalog_source='platform'）：行随平台的悬架方案/减振器类型变化；
2. 体系常量（catalog_source='system'）：主观一级/二级、平顺/操稳/转向指标，行固定；
3. 本地补录：接口没给、但业务要用的行或字段（source='local'）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, new_id, utcnow


class StructureSnapshot(Base):
    """外部接口原样快照。schemaVersion 变了可以回溯对比，不做任何解析。"""

    __tablename__ = "structure_snapshot"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str | None] = mapped_column(ForeignKey("platform.id", ondelete="SET NULL"))
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class StructureRow(Base):
    """行实例。

    owner_key = platform.id（平台行）或 '__system__'（体系常量行），
    用一列参与唯一约束，避免 (platform_id IS NULL) 在 SQLite/PG 下不去重的问题。
    """

    __tablename__ = "structure_row"
    __table_args__ = (
        UniqueConstraint("owner_key", "module_key", "section_key", "row_key"),
        Index("ix_structure_row_lookup", "owner_key", "module_key", "section_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_key: Mapped[str] = mapped_column(String(64), nullable=False)
    catalog_source: Mapped[str] = mapped_column(String(16), nullable=False)  # platform / system / local
    platform_id: Mapped[str | None] = mapped_column(ForeignKey("platform.id", ondelete="CASCADE"))
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    section_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)  # 前悬架 / 前排 / front ...
    row_key: Mapped[str] = mapped_column(String(300), nullable=False)                 # 指标 code 或 结构键
    attrs: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)           # 中文名、单位、方向、分组…
    catalog_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class StructureField(Base):
    """字段元数据：以接口为基线，允许本地覆盖与补录。

    auto_* 永远由接口同步覆盖，label_zh / unit 是本地的覆盖值，source='local' 的
    字段接口根本不认识，同步时不会被清掉。
    """

    __tablename__ = "structure_field"
    __table_args__ = (
        UniqueConstraint("module_key", "field_key"),
        Index("ix_structure_field_lookup", "module_key", "is_active", "sort_no"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    module_key: Mapped[str] = mapped_column(String(64), nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    auto_label: Mapped[str | None] = mapped_column(String(128))     # 接口给的名字
    auto_unit: Mapped[str | None] = mapped_column(String(32))
    label_zh: Mapped[str | None] = mapped_column(String(128))       # 本地覆盖
    unit: Mapped[str | None] = mapped_column(String(32))            # 本地覆盖
    value_type: Mapped[str] = mapped_column(String(16), default="number", nullable=False)  # number/text/enum
    direction: Mapped[str | None] = mapped_column(String(8))        # min / max / range
    source: Mapped[str] = mapped_column(String(16), default="external", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    @property
    def display_label(self) -> str:
        return self.label_zh or self.auto_label or self.field_key

    @property
    def display_unit(self) -> str | None:
        return self.unit or self.auto_unit