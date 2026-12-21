from app.models.access import Approval, ScopeMember
from app.models.audit import AuditEvent
from app.models.base import Base, TimestampMixin, new_id, utcnow
from app.models.notify import Notification, ReminderRule
from app.models.project import Attachment, Project, SubProject
from app.models.refdata import Platform, UserAccount, VehicleRef
from app.models.structure import StructureField, StructureModule, StructureRow
from app.models.value import (
    FormRow,
    FormValue,
    MetricValue,
    Note,
    VehiclePartChoice,
    VehicleSource,
)
from app.models.versioning import Revision, RevisionRef

__all__ = [
    "Base",
    "TimestampMixin",
    "new_id",
    "utcnow",
    # 基础实体
    "Platform",
    "VehicleRef",
    "UserAccount",
    # 项目实体
    "Project",
    "SubProject",
    "Attachment",
    # 结构层
    "StructureModule",
    "StructureRow",
    "StructureField",
    # 版本层
    "Revision",
    "RevisionRef",
    # 值层
    "MetricValue",
    "FormValue",
    "FormRow",
    "VehicleSource",
    "VehiclePartChoice",
    "Note",
    # 二期：权限审批 / 提醒通知 / 审计
    "ScopeMember",
    "Approval",
    "ReminderRule",
    "Notification",
    "AuditEvent",
]