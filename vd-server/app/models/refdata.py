"""基础实体：平台、车型库、用户账号。

品牌 / 悬架方案 / 减振器类型不建表：品牌是常量，方案与减振器类型从 structure_row 派生。
"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, new_id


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


class UserAccount(Base, TimestampMixin):
    __tablename__ = "user_account"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    employee_no: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str] = mapped_column(String(128), nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)