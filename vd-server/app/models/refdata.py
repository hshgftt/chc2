"""字典层：平台、方案、车型、用户。

指标字段不在这里 —— 它们由外部结构接口驱动，见 structure.py。
"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


class Brand(Base):
    __tablename__ = "brand"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Platform(Base, TimestampMixin):
    __tablename__ = "platform"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)  # 定位键，永不改名
    name: Mapped[str] = mapped_column(String(64), nullable=False)               # 展示名，可改
    platform_type: Mapped[str | None] = mapped_column(String(32))
    has_high_low: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    external_platform_id: Mapped[int | None] = mapped_column(Integer)           # 外部接口的 platformId
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class PlatformScheme(Base):
    """悬架 / 动力总成方案。对应结构接口 suspension、powertrain 模块的行。

    方案是"维度"的来源：同一个衬套在不同悬架方案下是不同实例。
    """

    __tablename__ = "platform_scheme"
    __table_args__ = (
        UniqueConstraint("platform_id", "domain", "category", "scheme_type", "scheme_name"),
        Index("ix_platform_scheme_lookup", "platform_id", "domain", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str] = mapped_column(ForeignKey("platform.id", ondelete="CASCADE"), nullable=False)
    domain: Mapped[str] = mapped_column(String(16), nullable=False)       # suspension / powertrain
    category: Mapped[str] = mapped_column(String(16), nullable=False)     # 前悬架 / 后悬架 / 前动力总成
    scheme_type: Mapped[str | None] = mapped_column(String(32))
    scheme_name: Mapped[str] = mapped_column(String(64), nullable=False)
    track_width_text: Mapped[str | None] = mapped_column(String(32))      # "1670±10mm" 只能存字符串
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class PlatformDamperType(Base):
    __tablename__ = "platform_damper_type"
    __table_args__ = (UniqueConstraint("platform_id", "damper_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    platform_id: Mapped[str] = mapped_column(ForeignKey("platform.id", ondelete="CASCADE"), nullable=False)
    damper_type: Mapped[str] = mapped_column(String(32), nullable=False)
    sort_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class VehicleRef(Base):
    """车型库（外部 VD 数据 / 基础车）。raw 整包保留，便于后续解析新字段。"""

    __tablename__ = "vehicle_ref"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    full_name: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)  # 品牌-车型-年-配置-VIN
    brand: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(128))
    model_year: Mapped[str | None] = mapped_column(String(16))
    config: Mapped[str | None] = mapped_column(String(128))
    vin: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(16), default="external", nullable=False)
    raw: Mapped[dict | None] = mapped_column(JSON)


class UserAccount(Base):
    __tablename__ = "user_account"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    employee_no: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str | None] = mapped_column(String(128))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)