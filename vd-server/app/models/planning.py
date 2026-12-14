"""开发策划 - 调校策划 / 工作阶段策划 / 项目节点。

三个关键改造：
1. 调校策划 4 张表 → 一张主表（共享列）+ 4 张 1:1 子表（领域列），既不是 30 列宽稀疏表，
   也不是 EAV；
2. 工作阶段策划 22 列 → 一行一台车 + 20 个事项行，一键视同变成批量改 state；
3. 三态日期单元格（截止日期/视同/不涉及）→ state + date_value + ref_sub_project_id，
   不再用 "视同XXX" 字符串前缀。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class TuningPlan(Base, TimestampMixin):
    __tablename__ = "tuning_plan"
    __table_args__ = (
        UniqueConstraint("revision_id", "sub_project_id", "domain", "seq"),
        Index("ix_tuning_plan_lookup", "revision_id", "sub_project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)
    domain: Mapped[str] = mapped_column(String(32), nullable=False)  # damper/spring_stabilizer/tire/steering
    seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # 策划结果四态：new 全新调校 / borrow 借用 / same 视同 / other 其它
    result_kind: Mapped[str | None] = mapped_column(String(16))
    result_ref_project_id: Mapped[str | None] = mapped_column(ForeignKey("project.id", ondelete="SET NULL"))
    result_ref_sub_project_id: Mapped[str | None] = mapped_column(ForeignKey("sub_project.id", ondelete="SET NULL"))
    result_note: Mapped[str | None] = mapped_column(Text)   # 其它 → 补充说明；借用 → 备注
    logic_note: Mapped[str | None] = mapped_column(Text)    # 策划逻辑


class TuningPlanDamper(Base):
    __tablename__ = "tuning_plan_damper"

    plan_id: Mapped[str] = mapped_column(ForeignKey("tuning_plan.id", ondelete="CASCADE"), primary_key=True)
    damper_type: Mapped[str | None] = mapped_column(String(32))
    valve_type: Mapped[str | None] = mapped_column(String(64))     # 阀系
    valve_version: Mapped[str | None] = mapped_column(String(32))
    supplier: Mapped[str | None] = mapped_column(String(64))


class TuningPlanSpringStabilizer(Base):
    __tablename__ = "tuning_plan_spring_stabilizer"

    plan_id: Mapped[str] = mapped_column(ForeignKey("tuning_plan.id", ondelete="CASCADE"), primary_key=True)
    spring_type: Mapped[str | None] = mapped_column(String(32))
    spring_supplier: Mapped[str | None] = mapped_column(String(64))
    stabilizer_type: Mapped[str | None] = mapped_column(String(32))
    stabilizer_supplier: Mapped[str | None] = mapped_column(String(64))


class TuningPlanTire(Base):
    __tablename__ = "tuning_plan_tire"

    plan_id: Mapped[str] = mapped_column(ForeignKey("tuning_plan.id", ondelete="CASCADE"), primary_key=True)
    front_tire_spec: Mapped[str | None] = mapped_column(String(64))
    front_supplier: Mapped[str | None] = mapped_column(String(64))
    rear_tire_spec: Mapped[str | None] = mapped_column(String(64))
    rear_supplier: Mapped[str | None] = mapped_column(String(64))


class TuningPlanSteering(Base):
    __tablename__ = "tuning_plan_steering"

    plan_id: Mapped[str] = mapped_column(ForeignKey("tuning_plan.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str | None] = mapped_column(String(64))
    hardware_supplier: Mapped[str | None] = mapped_column(String(64))
    software_supplier: Mapped[str | None] = mapped_column(String(64))


class Checklist(Base):
    """工作阶段策划 / 进程管控表 统一成「阶段 × 事项」矩阵。

    kind = work_stage：一台车一条 plan，20 个事项行（阶段列为行）
    kind = process_control：一台车每个阶段一条 plan（stage_code 有值），事项为文档项
    """

    __tablename__ = "checklist"
    __table_args__ = (UniqueConstraint("revision_id", "sub_project_id", "kind", "stage_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    stage_code: Mapped[str | None] = mapped_column(String(32))     # process_control 用；work_stage 为 NULL
    category: Mapped[str | None] = mapped_column(String(8))        # Ⅰ/Ⅱ/Ⅲ 类，仅 work_stage
    seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ChecklistItem(Base):
    __tablename__ = "checklist_item"
    __table_args__ = (UniqueConstraint("checklist_id", "item_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    checklist_id: Mapped[str] = mapped_column(ForeignKey("checklist.id", ondelete="CASCADE"), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str | None] = mapped_column(String(8))           # yes/no/same/na
    ref_sub_project_id: Mapped[str | None] = mapped_column(ForeignKey("sub_project.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(300))


class MilestonePlan(Base):
    __tablename__ = "milestone_plan"
    __table_args__ = (UniqueConstraint("revision_id", "sub_project_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)


class MilestoneItem(Base):
    __tablename__ = "milestone_item"
    __table_args__ = (UniqueConstraint("plan_id", "node_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    plan_id: Mapped[str] = mapped_column(ForeignKey("milestone_plan.id", ondelete="CASCADE"), nullable=False)
    node_code: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str | None] = mapped_column(String(8))           # date/same/na
    date_value: Mapped[date | None] = mapped_column(Date)
    ref_sub_project_id: Mapped[str | None] = mapped_column(ForeignKey("sub_project.id", ondelete="SET NULL"))