"""开发策划聚合读写。

页面装配放在后端一次给全（约 200 行数据），避免前端 10+ 个请求串行 + 互相依赖：
原系统就是「先拿版本线、再回填主表、再恢复停靠版本」的顺序敏感初始化，
还踩过"活跃版本号未返回时把升版原因抹空"的并发 bug。
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import (
    Checklist,
    ChecklistItem,
    MilestoneItem,
    MilestonePlan,
    PerfImprovement,
    Project,
    ProjectFile,
    ProjectProfile,
    Revision,
    RevisionRefPin,
    SubProject,
    SubProjectProfile,
    TuningPlan,
    TuningPlanDamper,
    TuningPlanSpringStabilizer,
    TuningPlanSteering,
    TuningPlanTire,
    VehicleParam,
    new_id,
)
from app.schemas import (
    ChecklistItemOut,
    ChecklistOut,
    ColumnOut,
    FileOut,
    MilestoneItemOut,
    PlanningView,
    ProfileOut,
    RevisionOut,
    SubProjectOut,
    TuningPlanDetailOut,
    TuningPlanOut,
    VehicleParamOut,
)
from app.services import versioning as vs


def to_decimal(value: float | int | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


PROCESS_ITEM_CODES: dict[str, list[str]] = {
    stage_code: [code for code, _label in docs] for stage_code, _label, docs in C.PROCESS_CONTROL_STAGES
}


def revision_out(rev: Revision | None, *, editable: bool = False) -> RevisionOut:
    if rev is None:
        raise vs.RevisionNotFound("版本不存在")
    data = RevisionOut.model_validate(rev)
    data.is_editable = editable and rev.status == C.REV_DRAFT
    return data


# ------------------------------------------------------------------ 读
def get_planning_view(session: Session, project_id: str, revision: str | None = None) -> PlanningView:
    project = session.get(Project, project_id)
    if project is None:
        raise LookupError("项目不存在")

    rev = vs.resolve_revision(session, C.SCOPE_PROJECT, project_id, revision)
    if rev is None:
        raise vs.RevisionNotFound("项目还没有任何版本，请先初始化")

    profile = session.execute(
        select(ProjectProfile).where(ProjectProfile.revision_id == rev.id)
    ).scalar_one_or_none()

    dirs: list[str] = []
    profile_out: ProfileOut | None = None
    if profile is not None:
        dirs = list(
            session.execute(
                select(PerfImprovement.direction).where(PerfImprovement.profile_id == profile.id)
            ).scalars()
        )
        profile_out = ProfileOut.model_validate(profile)
        profile_out.perf_improve_directions = dirs

    files = [
        FileOut.model_validate(row)
        for row in session.execute(
            select(ProjectFile).where(ProjectFile.revision_id == rev.id).order_by(ProjectFile.seq)
        ).scalars()
    ]

    sub_projects = _load_sub_projects(session, project_id, rev.id)

    return PlanningView(
        revision=revision_out(rev, editable=True),
        project={"id": project.id, "code": project.code, "name": project.name, "platform_id": project.platform_id},
        profile=profile_out,
        files=files,
        sub_projects=sub_projects,
    )


def _load_sub_projects(session: Session, project_id: str, revision_id: str) -> list[SubProjectOut]:
    subs = list(
        session.execute(
            select(SubProject).where(SubProject.project_id == project_id).order_by(SubProject.seq)
        ).scalars()
    )
    if not subs:
        return []

    profiles = {
        row.sub_project_id: row
        for row in session.execute(
            select(SubProjectProfile).where(SubProjectProfile.revision_id == revision_id)
        ).scalars()
    }
    params = {
        row.sub_project_id: row
        for row in session.execute(
            select(VehicleParam).where(VehicleParam.revision_id == revision_id)
        ).scalars()
    }
    plans: dict[str, list[TuningPlan]] = {}
    for row in session.execute(
        select(TuningPlan)
        .where(TuningPlan.revision_id == revision_id)
        .order_by(TuningPlan.sub_project_id, TuningPlan.seq)
    ).scalars():
        plans.setdefault(row.sub_project_id, []).append(row)

    checklists: dict[str, list[Checklist]] = {}
    for row in session.execute(
        select(Checklist).where(Checklist.revision_id == revision_id).order_by(Checklist.seq)
    ).scalars():
        checklists.setdefault(row.sub_project_id, []).append(row)

    milestones = {
        row.sub_project_id: row
        for row in session.execute(
            select(MilestonePlan).where(MilestonePlan.revision_id == revision_id)
        ).scalars()
    }

    result: list[SubProjectOut] = []
    for sub in subs:
        sub_profile = profiles.get(sub.id)
        dto = SubProjectOut(
            id=sub.id,
            name=sub.name,
            platform_id=sub.platform_id,
            seq=sub.seq,
            front_scheme_id=sub_profile.front_scheme_id if sub_profile else None,
            rear_scheme_id=sub_profile.rear_scheme_id if sub_profile else None,
            vehicle_param=VehicleParamOut.model_validate(params[sub.id]) if sub.id in params else None,
            tuning_plans=[_plan_out(session, p) for p in plans.get(sub.id, [])],
            checklists=[_checklist_out(session, c) for c in checklists.get(sub.id, [])],
            milestones=_milestone_out(session, milestones.get(sub.id)),
        )
        result.append(dto)
    return result


def _plan_out(session: Session, plan: TuningPlan) -> TuningPlanOut:
    detail = TuningPlanDetailOut()
    if plan.domain == "damper":
        row = session.get(TuningPlanDamper, plan.id)
        if row:
            detail = TuningPlanDetailOut(
                damper_type=row.damper_type,
                valve_type=row.valve_type,
                valve_version=row.valve_version,
                supplier=row.supplier,
            )
    elif plan.domain == "spring_stabilizer":
        row = session.get(TuningPlanSpringStabilizer, plan.id)
        if row:
            detail = TuningPlanDetailOut(
                spring_type=row.spring_type,
                spring_supplier=row.spring_supplier,
                stabilizer_type=row.stabilizer_type,
                stabilizer_supplier=row.stabilizer_supplier,
            )
    elif plan.domain == "tire":
        row = session.get(TuningPlanTire, plan.id)
        if row:
            detail = TuningPlanDetailOut(
                front_tire_spec=row.front_tire_spec,
                front_supplier=row.front_supplier,
                rear_tire_spec=row.rear_tire_spec,
                rear_supplier=row.rear_supplier,
            )
    elif plan.domain == "steering":
        row = session.get(TuningPlanSteering, plan.id)
        if row:
            detail = TuningPlanDetailOut(
                model=row.model, hardware_supplier=row.hardware_supplier, software_supplier=row.software_supplier
            )

    out = TuningPlanOut.model_validate(plan)
    out.detail = detail
    return out


def _checklist_out(session: Session, checklist: Checklist) -> ChecklistOut:
    items = list(
        session.execute(
            select(ChecklistItem)
            .where(ChecklistItem.checklist_id == checklist.id)
            .order_by(ChecklistItem.item_code)
        ).scalars()
    )
    out = ChecklistOut.model_validate(checklist)
    out.items = [ChecklistItemOut.model_validate(i) for i in items]
    return out


def _milestone_out(session: Session, plan: MilestonePlan | None) -> list[MilestoneItemOut]:
    if plan is None:
        return []
    items = list(session.execute(select(MilestoneItem).where(MilestoneItem.plan_id == plan.id)).scalars())
    order = {code: idx for idx, (code, _) in enumerate(C.MILESTONE_NODES)}
    items.sort(key=lambda i: order.get(i.node_code, 99))
    return [MilestoneItemOut.model_validate(i) for i in items]


# ------------------------------------------------------------------ 初始化 / 写
def init_project_structure(session: Session, project: Project, revision_id: str, sub_project_names: list[str]) -> None:
    """项目创建时铺好子项目、空参数行、20+6 张清单、10 个节点行。

    这样前端进页面就有完整骨架，不需要"点一下保存才生成表"。
    """
    for idx, name in enumerate(sub_project_names):
        sub = SubProject(
            id=new_id(),
            project_id=project.id,
            name=name,
            platform_id=project.platform_id,
            seq=idx,
        )
        session.add(sub)
        session.flush()
        session.add(SubProjectProfile(id=new_id(), revision_id=revision_id, sub_project_id=sub.id))
        session.add(VehicleParam(id=new_id(), revision_id=revision_id, sub_project_id=sub.id))
        session.add(
            Checklist(
                id=new_id(),
                revision_id=revision_id,
                sub_project_id=sub.id,
                kind="work_stage",
                category=None,
                seq=0,
            )
        )
        for stage_code, _label, docs in C.PROCESS_CONTROL_STAGES:
            session.add(
                Checklist(
                    id=new_id(),
                    revision_id=revision_id,
                    sub_project_id=sub.id,
                    kind="process_control",
                    stage_code=stage_code,
                    seq=len(C.PROCESS_CONTROL_STAGES),
                )
            )
        m_plan = MilestonePlan(id=new_id(), revision_id=revision_id, sub_project_id=sub.id)
        session.add(m_plan)
        session.flush()
        for node_code, _label in C.MILESTONE_NODES:
            session.add(MilestoneItem(id=new_id(), plan_id=m_plan.id, node_code=node_code))

    session.flush()

    # 清单事项行
    for checklist in session.execute(
        select(Checklist).where(Checklist.revision_id == revision_id)
    ).scalars():
        if checklist.kind == "work_stage":
            codes = [code for code, _ in C.WORK_STAGE_ITEMS]
        else:
            codes = PROCESS_ITEM_CODES.get(checklist.stage_code or "", [])
        for code in codes:
            session.add(ChecklistItem(id=new_id(), checklist_id=checklist.id, item_code=code))
    session.flush()


def upsert_profile(
    session: Session,
    revision_id: str,
    project_id: str,
    patch: dict,
    directions: list[str] | None = None,
) -> ProjectProfile:
    profile = session.execute(
        select(ProjectProfile).where(
            ProjectProfile.revision_id == revision_id, ProjectProfile.project_id == project_id
        )
    ).scalar_one_or_none()
    if profile is None:
        profile = ProjectProfile(id=new_id(), revision_id=revision_id, project_id=project_id)
        session.add(profile)
        session.flush()

    for key, value in patch.items():
        if hasattr(profile, key):
            setattr(profile, key, value)

    if directions is not None:
        for row in session.execute(
            select(PerfImprovement).where(PerfImprovement.profile_id == profile.id)
        ).scalars():
            session.delete(row)
        session.flush()
        for direction in dict.fromkeys(directions):
            session.add(PerfImprovement(id=new_id(), profile_id=profile.id, direction=direction))

    session.flush()
    return profile


def upsert_vehicle_param(session: Session, revision_id: str, sub_project_id: str, patch: dict) -> VehicleParam:
    row = session.execute(
        select(VehicleParam).where(
            VehicleParam.revision_id == revision_id, VehicleParam.sub_project_id == sub_project_id
        )
    ).scalar_one_or_none()
    if row is None:
        row = VehicleParam(id=new_id(), revision_id=revision_id, sub_project_id=sub_project_id)
        session.add(row)
        session.flush()
    for key, value in patch.items():
        if value is None:
            continue
        setattr(row, key, value)
    session.flush()
    return row


def upsert_sub_project_profile(
    session: Session, revision_id: str, sub_project_id: str, patch: dict
) -> SubProjectProfile:
    row = session.execute(
        select(SubProjectProfile).where(
            SubProjectProfile.revision_id == revision_id, SubProjectProfile.sub_project_id == sub_project_id
        )
    ).scalar_one_or_none()
    if row is None:
        row = SubProjectProfile(id=new_id(), revision_id=revision_id, sub_project_id=sub_project_id)
        session.add(row)
        session.flush()
    for key, value in patch.items():
        setattr(row, key, value)
    session.flush()
    return row


def add_sub_project(session: Session, project: Project, revision_id: str, name: str, seq: int) -> SubProject:
    sub = SubProject(id=new_id(), project_id=project.id, name=name, platform_id=project.platform_id, seq=seq)
    session.add(sub)
    session.flush()
    session.add(SubProjectProfile(id=new_id(), revision_id=revision_id, sub_project_id=sub.id))
    session.add(VehicleParam(id=new_id(), revision_id=revision_id, sub_project_id=sub.id))
    session.add(Checklist(id=new_id(), revision_id=revision_id, sub_project_id=sub.id, kind="work_stage", seq=0))
    for stage_code, _label, docs in C.PROCESS_CONTROL_STAGES:
        cl = Checklist(
            id=new_id(),
            revision_id=revision_id,
            sub_project_id=sub.id,
            kind="process_control",
            stage_code=stage_code,
            seq=len(C.PROCESS_CONTROL_STAGES),
        )
        session.add(cl)
        session.flush()
        for doc_code, _ in docs:
            session.add(ChecklistItem(id=new_id(), checklist_id=cl.id, item_code=doc_code))
    m_plan = MilestonePlan(id=new_id(), revision_id=revision_id, sub_project_id=sub.id)
    session.add(m_plan)
    session.flush()
    for node_code, _ in C.MILESTONE_NODES:
        session.add(MilestoneItem(id=new_id(), plan_id=m_plan.id, node_code=node_code))
    session.flush()
    return sub


def get_checklist(session: Session, checklist_id: str) -> Checklist:
    checklist = session.get(Checklist, checklist_id)
    if checklist is None:
        raise LookupError("清单不存在")
    return checklist


def assume_same(session: Session, checklist_id: str, item_codes: list[str], source_sub_project_id: str) -> None:
    """一键视同：批量写 state=same + 来源子项目。

    原系统把值写成 "视同XXX" 字符串，既没法校验、也没法导出时还原项目 id。
    """
    for item in session.execute(
        select(ChecklistItem).where(
            ChecklistItem.checklist_id == checklist_id, ChecklistItem.item_code.in_(item_codes)
        )
    ).scalars():
        item.state = "same"
        item.ref_sub_project_id = source_sub_project_id
    session.flush()


def current_pin(session: Session, revision_id: str) -> RevisionRefPin | None:
    return session.get(RevisionRefPin, revision_id)