"""项目层：身份（不随版本变） + 版本化内容。

原系统把"业务键/审计列不进白名单"当成补丁，这里用结构解决：
project / sub_project 只存身份，凡是要升版的内容放 *_profile / vehicle_param。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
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

from app.models.base import Base, TimestampMixin, new_id


class Project(Base, TimestampMixin):
    __tablename__ = "project"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)  # 项目代号，跨项目唯一
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    platform_id: Mapped[str | None] = mapped_column(ForeignKey("platform.id", ondelete="SET NULL"))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("user_account.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)


class ProjectMember(Base):
    __tablename__ = "project_member"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # owner / editor / viewer


class SubProject(Base, TimestampMixin):
    """一等实体：所有业务表格的「项目」列都指向它。"""

    __tablename__ = "sub_project"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    platform_id: Mapped[str | None] = mapped_column(ForeignKey("platform.id", ondelete="SET NULL"))
    seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ProjectProfile(Base):
    """开发策划 - 项目级内容（原主表 22 字段）。"""

    __tablename__ = "project_profile"
    __table_args__ = (UniqueConstraint("revision_id", "project_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), nullable=False)

    brand_code: Mapped[str | None] = mapped_column(String(32))
    series: Mapped[str | None] = mapped_column(String(64))                 # 大系列
    is_export: Mapped[bool | None] = mapped_column(Boolean)
    sales_region: Mapped[str | None] = mapped_column(String(128))

    product_director: Mapped[str | None] = mapped_column(String(64))
    rd_manager: Mapped[str | None] = mapped_column(String(64))
    project_manager: Mapped[str | None] = mapped_column(String(64))
    perf_manager: Mapped[str | None] = mapped_column(String(64))

    project_type: Mapped[str | None] = mapped_column(String(32))
    project_type_note: Mapped[str | None] = mapped_column(Text)
    change_points: Mapped[str | None] = mapped_column(Text)                # 项目变化点
    background: Mapped[str | None] = mapped_column(Text)                  # 项目开发背景

    driving_style: Mapped[str | None] = mapped_column(String(128))        # 动力学驾驶风格定位
    market_position: Mapped[str | None] = mapped_column(String(8))        # L/A/C/U
    perf_improve_flag: Mapped[bool | None] = mapped_column(Boolean)       # 性能提升点：有/无
    perf_improve_note: Mapped[str | None] = mapped_column(Text)


class PerfImprovement(Base):
    """性能提升点方向（多选）。原系统编码成 "有-操控、舒适"，这里一行一个方向。"""

    __tablename__ = "perf_improvement"
    __table_args__ = (UniqueConstraint("profile_id", "direction"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(ForeignKey("project_profile.id", ondelete="CASCADE"), nullable=False)
    direction: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)


class SubProjectProfile(Base):
    """子项目级内容：前后悬架方案（其余字段在 vehicle_param）。"""

    __tablename__ = "sub_project_profile"
    __table_args__ = (UniqueConstraint("revision_id", "sub_project_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)
    front_scheme_id: Mapped[str | None] = mapped_column(ForeignKey("platform_scheme.id", ondelete="SET NULL"))
    rear_scheme_id: Mapped[str | None] = mapped_column(ForeignKey("platform_scheme.id", ondelete="SET NULL"))
    remark: Mapped[str | None] = mapped_column(Text)


class VehicleParam(Base):
    """整车参数及配置（原 32 列）。

    数值列用 NUMERIC(18,6)，带公差/单位的用字符串列 —— 轮距出现过 "1670±10mm"，
    存 INT 会直接丢信息。
    """

    __tablename__ = "vehicle_param"
    __table_args__ = (UniqueConstraint("revision_id", "sub_project_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"), nullable=False)

    # 尺寸 / 载荷 / 惯量
    wheelbase_mm: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    track_width_text: Mapped[str | None] = mapped_column(String(64))
    front_axle_load_half_kg: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    rear_axle_load_half_kg: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    design_mass_half_kg: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    front_axle_ratio_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    cg_height_mm: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    cg_y_mm: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    inertia_iyy: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    inertia_izz: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    ydi: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    pdi: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))

    # 转向
    steering_supplier: Mapped[str | None] = mapped_column(String(64))
    steering_type: Mapped[str | None] = mapped_column(String(32))          # C-EPS / DP-EPS / R-EPS / 线控转向
    rear_steer_supplier: Mapped[str | None] = mapped_column(String(64))
    rear_steer_type: Mapped[str | None] = mapped_column(String(32))
    rear_steer_max_angle: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))

    # 动力总成
    energy_type: Mapped[str | None] = mapped_column(String(16))            # 纯电 / 混动
    drive_type: Mapped[str | None] = mapped_column(String(16))             # 前驱 / 后驱 / 四驱
    accel_0_100_s: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    ev_range_km: Mapped[Decimal | None] = mapped_column(Numeric(9, 2))

    # 悬置
    mount_layout_front: Mapped[str | None] = mapped_column(String(16))
    mount_type_front: Mapped[str | None] = mapped_column(String(16))
    hydraulic_mount_pos_front: Mapped[str | None] = mapped_column(String(64))
    mount_layout_rear: Mapped[str | None] = mapped_column(String(16))
    mount_type_rear: Mapped[str | None] = mapped_column(String(16))
    hydraulic_mount_pos_rear: Mapped[str | None] = mapped_column(String(64))


class Attachment(Base):
    """附件只存对象存储的 key，不存外链；对外由 /api/v1/files/{id} 换取签名地址。"""

    __tablename__ = "attachment"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    file_name: Mapped[str] = mapped_column(String(300), nullable=False)
    mime: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    uploaded_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProjectFile(Base):
    """支撑文件。owner 可以是项目级（其它参考车、输入文件）或子项目级。"""

    __tablename__ = "project_file"
    __table_args__ = (Index("ix_project_file_owner", "revision_id", "project_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    revision_id: Mapped[str] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), nullable=False)
    sub_project_id: Mapped[str | None] = mapped_column(ForeignKey("sub_project.id", ondelete="CASCADE"))
    file_type: Mapped[str | None] = mapped_column(String(64))
    file_no: Mapped[str | None] = mapped_column(String(64))
    file_name: Mapped[str | None] = mapped_column(String(300))
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey("attachment.id", ondelete="SET NULL"))
    seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False)