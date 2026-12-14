from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.api.deps import get_actor, session_dep
from app.models import (
    Checklist,
    ChecklistItem,
    MilestoneItem,
    MilestonePlan,
    Project,
    ProjectMember,
    ProjectProfile,
    Revision,
    SubProject,
    SubProjectProfile,
    TuningPlan,
    TuningPlanDamper,
    TuningPlanSpringStabilizer,
    TuningPlanSteering,
    TuningPlanTire,
    UserAccount,
    VehicleParam,
    new_id,
)
from app.schemas import (
    AssumeSameIn,
    PlanningView,
    ProfilePatch,
    SubProjectIn,
    TuningPlanIn,
    VehicleParamPatch,
)
from app.services import planning as ps
from app.services import versioning as vs
from app.services.versioning import RevisionLocked, RevisionNotFound

router = APIRouter(tags=["开发策划"])


class ProjectCreateIn(BaseModel):
    code: str
    name: str
    platform_id: str | None = None
    sub_project_names: list[str] = []


@router.post("/projects", status_code=201)
def create_project(
    payload: ProjectCreateIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    """建项目 + V1 草稿。

    首发版不需要升版原因，草稿一进来就是可编辑态；发布动作才产生"版本"。
    """
    exists = session.execute(select(Project).where(Project.code == payload.code)).scalar_one_or_none()
    if exists is not None:
        raise HTTPException(status_code=409, detail="项目代号已存在")

    project = Project(id=new_id(), code=payload.code, name=payload.name, platform_id=payload.platform_id, owner_id=actor.id)
    session.add(project)
    session.flush()
    session.add(ProjectMember(id=new_id(), project_id=project.id, user_id=actor.id, role="owner"))

    draft = Revision(
        id=new_id(),
        scope_type=C.SCOPE_PROJECT,
        scope_id=project.id,
        rev_no=1,
        status=C.REV_DRAFT,
        created_by=actor.id,
    )
    session.add(draft)
    session.flush()

    ps.upsert_profile(
        session,
        draft.id,
        project.id,
        {"brand_code": None},
        directions=[],
    )
    ps.init_project_structure(session, project, draft.id, payload.sub_project_names or [payload.name])
    session.commit()
    return {"project_id": project.id, "revision_id": draft.id}


@router.get("/projects")
def list_projects(session: Session = Depends(session_dep)):
    rows = list(session.execute(select(Project).order_by(Project.created_at.desc())).scalars())
    result = []
    for project in rows:
        draft = vs.get_draft(session, C.SCOPE_PROJECT, project.id)
        published = vs.latest_published(session, C.SCOPE_PROJECT, project.id)
        result.append(
            {
                "id": project.id,
                "code": project.code,
                "name": project.name,
                "platform_id": project.platform_id,
                "draft_rev_no": draft.rev_no if draft else None,
                "published_rev_no": published.rev_no if published else None,
            }
        )
    return result


@router.get("/projects/{project_id}/planning", response_model=PlanningView)
def get_planning(
    project_id: str,
    revision: str | None = Query(default="current", description="current / latest / draft / 版本 id"),
    session: Session = Depends(session_dep),
):
    return ps.get_planning_view(session, project_id, revision)


@router.patch("/projects/{project_id}/planning", response_model=PlanningView)
def patch_planning(
    project_id: str,
    payload: ProfilePatch,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    data = payload.model_dump(exclude_unset=True)
    directions = data.pop("perf_improve_directions", None)
    ps.upsert_profile(session, draft.id, project_id, data, directions)
    session.commit()
    return ps.get_planning_view(session, project_id, "draft")


@router.post("/projects/{project_id}/planning/sub-projects", status_code=201)
def add_sub_project(
    project_id: str,
    payload: SubProjectIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    sub = ps.add_sub_project(session, project, draft.id, payload.name, payload.seq)
    session.commit()
    return {"sub_project_id": sub.id}


@router.put("/projects/{project_id}/planning/sub-projects/{sub_project_id}", response_model=PlanningView)
def update_sub_project(
    project_id: str,
    sub_project_id: str,
    payload: SubProjectIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    sub = session.get(SubProject, sub_project_id)
    if sub is None or sub.project_id != project_id:
        raise HTTPException(status_code=404, detail="子项目不存在")
    sub.name = payload.name
    sub.platform_id = payload.platform_id or sub.platform_id
    ps.upsert_sub_project_profile(
        session,
        draft.id,
        sub_project_id,
        {"front_scheme_id": payload.front_scheme_id, "rear_scheme_id": payload.rear_scheme_id},
    )
    session.commit()
    return ps.get_planning_view(session, project_id, "draft")


@router.put("/projects/{project_id}/planning/sub-projects/{sub_project_id}/vehicle-param", response_model=PlanningView)
def put_vehicle_param(
    project_id: str,
    sub_project_id: str,
    payload: VehicleParamPatch,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    ps.upsert_vehicle_param(session, draft.id, sub_project_id, payload.model_dump(exclude_unset=True))
    session.commit()
    return ps.get_planning_view(session, project_id, "draft")


# ------------------------------------------------------------------ 调校策划
def _write_detail(session: Session, plan: TuningPlan, detail) -> None:
    data = detail.model_dump(exclude_unset=True) if detail else {}
    model_map = {
        "damper": (TuningPlanDamper, ["damper_type", "valve_type", "valve_version", "supplier"]),
        "spring_stabilizer": (
            TuningPlanSpringStabilizer,
            ["spring_type", "spring_supplier", "stabilizer_type", "stabilizer_supplier"],
        ),
        "tire": (TuningPlanTire, ["front_tire_spec", "front_supplier", "rear_tire_spec", "rear_supplier"]),
        "steering": (TuningPlanSteering, ["model", "hardware_supplier", "software_supplier"]),
    }
    model, fields = model_map[plan.domain]
    row = session.get(model, plan.id)
    if row is None:
        row = model(plan_id=plan.id)
        session.add(row)
    for field in fields:
        if field in data:
            setattr(row, field, data[field])


@router.post("/projects/{project_id}/planning/sub-projects/{sub_project_id}/tuning-plans", status_code=201)
def create_tuning_plan(
    project_id: str,
    sub_project_id: str,
    payload: TuningPlanIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    if payload.domain not in C.TUNING_DOMAIN_LABELS:
        raise HTTPException(status_code=400, detail="未知调校领域")
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    plan = TuningPlan(
        id=new_id(),
        revision_id=draft.id,
        sub_project_id=sub_project_id,
        domain=payload.domain,
        seq=payload.seq,
        result_kind=payload.result_kind,
        result_ref_project_id=payload.result_ref_project_id,
        result_ref_sub_project_id=payload.result_ref_sub_project_id,
        result_note=payload.result_note,
        logic_note=payload.logic_note,
    )
    session.add(plan)
    session.flush()
    _write_detail(session, plan, payload.detail)
    session.commit()
    return {"tuning_plan_id": plan.id}


@router.patch("/projects/{project_id}/planning/tuning-plans/{plan_id}", response_model=PlanningView)
def patch_tuning_plan(
    project_id: str,
    plan_id: str,
    payload: TuningPlanIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    plan = session.get(TuningPlan, plan_id)
    if plan is None or plan.revision_id != draft.id:
        raise HTTPException(status_code=404, detail="调校策划行不存在")
    for field in ("seq", "result_kind", "result_ref_project_id", "result_ref_sub_project_id", "result_note", "logic_note"):
        value = getattr(payload, field)
        if value is not None:
            setattr(plan, field, value)
    _write_detail(session, plan, payload.detail)
    session.commit()
    return ps.get_planning_view(session, project_id, "draft")


@router.delete("/projects/{project_id}/planning/tuning-plans/{plan_id}", status_code=204)
def delete_tuning_plan(
    project_id: str,
    plan_id: str,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    plan = session.get(TuningPlan, plan_id)
    if plan is None or plan.revision_id != draft.id:
        raise HTTPException(status_code=404, detail="调校策划行不存在")
    session.delete(plan)
    session.commit()


# ------------------------------------------------------------------ 清单 / 节点
class ChecklistItemPatch(BaseModel):
    state: str | None = None
    ref_sub_project_id: str | None = None
    note: str | None = None


@router.put("/planning/checklists/{checklist_id}/items/{item_code}")
def put_checklist_item(
    checklist_id: str,
    item_code: str,
    payload: ChecklistItemPatch,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    checklist = session.get(Checklist, checklist_id)
    if checklist is None:
        raise HTTPException(status_code=404, detail="清单不存在")
    vs.require_draft(session, C.SCOPE_PROJECT, _project_of_checklist(session, checklist))

    item = session.execute(
        select(ChecklistItem).where(
            ChecklistItem.checklist_id == checklist_id, ChecklistItem.item_code == item_code
        )
    ).scalar_one_or_none()
    if item is None:
        item = ChecklistItem(id=new_id(), checklist_id=checklist_id, item_code=item_code)
        session.add(item)
    if payload.state is not None:
        if payload.state not in C.CHECK_STATES:
            raise HTTPException(status_code=400, detail="state 取值非法")
        item.state = payload.state
    item.ref_sub_project_id = payload.ref_sub_project_id
    item.note = payload.note
    session.commit()
    return {"checklist_id": checklist_id, "item_code": item_code, "state": item.state}


@router.post("/planning/checklists/{checklist_id}/assume-same")
def assume_same(
    checklist_id: str,
    payload: AssumeSameIn,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    checklist = session.get(Checklist, checklist_id)
    if checklist is None:
        raise HTTPException(status_code=404, detail="清单不存在")
    vs.require_draft(session, C.SCOPE_PROJECT, _project_of_checklist(session, checklist))
    ps.assume_same(session, checklist_id, payload.item_codes, payload.source_sub_project_id)
    session.commit()
    return {"checklist_id": checklist_id, "updated": len(payload.item_codes)}


class MilestonePatch(BaseModel):
    state: str | None = None
    date_value: date | None = None
    ref_sub_project_id: str | None = None


@router.put("/projects/{project_id}/planning/sub-projects/{sub_project_id}/milestones/{node_code}")
def put_milestone(
    project_id: str,
    sub_project_id: str,
    node_code: str,
    payload: MilestonePatch,
    session: Session = Depends(session_dep),
    actor: UserAccount = Depends(get_actor),
):
    draft = vs.require_draft(session, C.SCOPE_PROJECT, project_id)
    plan = session.execute(
        select(MilestonePlan).where(
            MilestonePlan.revision_id == draft.id, MilestonePlan.sub_project_id == sub_project_id
        )
    ).scalar_one_or_none()
    if plan is None:
        plan = MilestonePlan(id=new_id(), revision_id=draft.id, sub_project_id=sub_project_id)
        session.add(plan)
        session.flush()
    item = session.execute(
        select(MilestoneItem).where(MilestoneItem.plan_id == plan.id, MilestoneItem.node_code == node_code)
    ).scalar_one_or_none()
    if item is None:
        item = MilestoneItem(id=new_id(), plan_id=plan.id, node_code=node_code)
        session.add(item)
    if payload.state is not None:
        if payload.state not in {"date", "same", "na"}:
            raise HTTPException(status_code=400, detail="state 取值非法")
        item.state = payload.state
    item.date_value = payload.date_value
    item.ref_sub_project_id = payload.ref_sub_project_id
    session.commit()
    return {"node_code": node_code, "state": item.state}


def _project_of_checklist(session: Session, checklist: Checklist) -> str:
    sub = session.get(SubProject, checklist.sub_project_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="子项目不存在")
    return sub.project_id