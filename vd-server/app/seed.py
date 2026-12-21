"""种子数据：结构（体系常量 + 平台 JSON）+ 一个可点开的示例项目。

幂等：已存在用户就直接跳过。
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import (
    Platform,
    Project,
    Revision,
    StructureRow,
    SubProject,
    UserAccount,
    VehiclePartChoice,
    VehicleRef,
    new_id,
)
from app.schemas import CellIn, FormValueIn, SourceIn, TuningPlanDetailOut, TuningPlanIn
from app.seed_metrics import CATALOG_VERSION, METRICS
from app.services import authz
from app.services import notify as notify_svc
from app.services import pageview as pv
from app.services import planning as ps
from app.services import structure as st
from app.services import versioning as vs

FIXTURE_PATH = Path(__file__).resolve().parent / "seed_data" / "platform_fixture.json"


def platform_fixture_payload(detail_id: str | None = None) -> dict:
    """平台表格结构接口的完整 fixture（35 个模块，对齐《平台表格结构接口说明 v2.0》）。

    detail_id 指定时只保留该平台的 detail（供没有外部 platformId 的本地平台复用）。
    """
    with FIXTURE_PATH.open(encoding="utf-8") as fh:
        raw = json.load(fh)
    data = raw.get("data") if isinstance(raw, dict) and "data" in raw else raw
    details = data.get("platformDetails") or {}
    if detail_id is not None:
        picked = details.get(str(detail_id))
        if picked is None:
            picked = next(iter(details.values())) if details else None
        details = {str(detail_id): picked} if picked is not None else {}
    return {
        "schemaVersion": data.get("schemaVersion") or "2.0",
        "generatedAt": data.get("generatedAt"),
        "moduleCatalog": data.get("moduleCatalog") or [],
        "platformCount": len(details),
        "platformList": data.get("platformList") or [],
        "platformDetails": details,
    }

PLATFORMS = [
    ("FEA", "FEA", "纯电", False, 1),
    ("R0", "R0", "混动", True, 2),
    ("R1", "R1", "纯电", True, 3),
]

VEHICLES = [
    "比亚迪-汉-2023-605KM尊贵型-LGXCE4CB1P0000001",
    "比亚迪-海豹-2023-550KM四驱性能版-LGXCE4CB1P0000002",
    "特斯拉-Model 3-2022-后驱版-LRW3E7FA0NC000003",
    "大众-ID.4-2022-长续航版-LSVAA27C0N2000004",
    "比亚迪-宋PLUS-2023-DMi 110KM-LGXCE4CB1P0000005",
]

USERS = [
    ("10000", "管理员", "admin@example.com", True),
    ("10086", "刘博", "liubo@example.com", False),
    ("10087", "平台主管", "platform.lead@example.com", False),
]

BUS_KEYS = ["x", "y", "z", "tx", "ty", "tz"]
HARDPOINT_AXES = ["x", "y", "z"]


def seed_all(session: Session) -> None:
    if session.execute(select(UserAccount).limit(1)).scalar_one_or_none() is not None:
        return

    for employee_no, name, email, is_admin in USERS:
        session.add(UserAccount(id=new_id(), employee_no=employee_no, name=name, email=email, is_admin=is_admin))

    platforms: dict[str, Platform] = {}
    for idx, (code, name, ptype, has_hl, ext_id) in enumerate(PLATFORMS):
        platform = Platform(
            id=new_id(),
            code=code,
            name=name,
            platform_type=ptype,
            has_high_low=has_hl,
            external_platform_id=ext_id,
            sort_no=idx,
        )
        session.add(platform)
        platforms[code] = platform
    session.flush()

    for name in VEHICLES:
        parts = name.split("-")
        session.add(
            VehicleRef(
                id=new_id(),
                full_name=name,
                brand=parts[0] if len(parts) > 0 else None,
                model=parts[1] if len(parts) > 1 else None,
                model_year=parts[2] if len(parts) > 2 else None,
                config=parts[3] if len(parts) > 3 else None,
                vin=parts[4] if len(parts) > 4 else None,
                source="external",
            )
        )
    session.flush()

    _seed_system_catalog(session)
    # 平台结构来自接口 fixture（35 个模块）：FEA→detail 1，R0→detail 2，R1 复用 detail 1
    st.sync_platform_structure(session, platforms["FEA"].id, platform_fixture_payload("1"))
    st.sync_platform_structure(session, platforms["R0"].id, platform_fixture_payload("2"))
    st.sync_platform_structure(session, platforms["R1"].id, platform_fixture_payload("1"))
    session.flush()

    _seed_demo_project(session, platforms["FEA"])
    _seed_platform_dev(session, platforms["FEA"])
    _seed_members_and_reminders(session, platforms, actor=_user(session, "10000"))
    session.commit()


def _user(session: Session, employee_no: str) -> UserAccount | None:
    return session.execute(
        select(UserAccount).where(UserAccount.employee_no == employee_no)
    ).scalar_one_or_none()


def _seed_members_and_reminders(session: Session, platforms: dict[str, Platform], actor: UserAccount | None) -> None:
    """演示授权：管理员=owner，刘博(10086)=编辑，平台主管(10087)=审批人。

    授权挂在平台与项目两条 scope 上；子项目版本轨沿作用域链继承项目的授权。
    """
    admin = actor or _user(session, "10000")
    editor = _user(session, "10086")
    approver = _user(session, "10087")
    project = session.execute(select(Project).where(Project.code == "VD-PJ-001")).scalar_one_or_none()
    if project is not None:
        authz.ensure_owner(session, C.SCOPE_PROJECT, project.id, admin.id)
        if editor is not None:
            authz.assign_member(session, admin, C.SCOPE_PROJECT, project.id, editor.id, authz.ROLE_EDITOR, "")
        if approver is not None:
            authz.assign_member(session, admin, C.SCOPE_PROJECT, project.id, approver.id, authz.ROLE_APPROVER, "")
    for platform in platforms.values():
        authz.ensure_owner(session, C.SCOPE_PLATFORM, platform.id, admin.id)
        if editor is not None:
            authz.assign_member(session, admin, C.SCOPE_PLATFORM, platform.id, editor.id, authz.ROLE_EDITOR, "")
        if approver is not None:
            authz.assign_member(session, admin, C.SCOPE_PLATFORM, platform.id, approver.id, authz.ROLE_APPROVER, "")
    # 默认提醒规则：项目节点提前 30 天、平台节点提前 14 天、审批待办超 2 天
    if project is not None:
        notify_svc.create_reminder(session, admin, scope_type=C.SCOPE_PROJECT, scope_id=project.id, rule_type="node_due", offset_days=30)
        notify_svc.create_reminder(session, admin, scope_type=C.SCOPE_PROJECT, scope_id=project.id, rule_type="approval_pending", offset_days=2)
    fea = platforms.get("FEA")
    if fea is not None:
        notify_svc.create_reminder(session, admin, scope_type=C.SCOPE_PLATFORM, scope_id=fea.id, rule_type="node_due", offset_days=14)
    session.flush()


# ------------------------------------------------------------------ 体系常量（行固定，不随平台变）
def _seed_system_catalog(session: Session) -> None:
    for metric in METRICS:
        module_key = C.SYSTEM_MODULES[metric["panel_code"]]
        attrs = {
            "_name": metric["name_zh"],
            "group": metric["group_name"],
            "unit": metric["unit"],
            "direction": metric["direction"],
            "form": metric["default_form"],
            "name_en": metric.get("name_en"),
            "panel_code": metric["panel_code"],
        }
        if metric["panel_code"] in (C.PANEL_SUBJ_L1, C.PANEL_SUBJ_L2):
            attrs["level"] = "l1" if metric["panel_code"] == C.PANEL_SUBJ_L1 else "l2"
        session.add(
            StructureRow(
                id=new_id(),
                owner_key=C.SYSTEM_OWNER_KEY,
                catalog_source=C.CATALOG_SYSTEM,
                platform_id=None,
                module_key=module_key,
                section_key="",
                row_key=metric["code"],
                attrs=attrs,
                catalog_version=CATALOG_VERSION,
                sort_no=metric["sort_no"],
            )
        )
    for idx, (panel_code, module_key) in enumerate(C.SYSTEM_MODULES.items()):
        st.upsert_module(
            session,
            C.SYSTEM_OWNER_KEY,
            None,
            module_key,
            module_name=C.PANEL_LABELS.get(panel_code, module_key),
            columns=[{"key": C.FIELD_TARGET, "label": "目标值"}],
            sort_no=idx,
        )
    for module_key in C.SYSTEM_MODULES.values():
        st.register_local_field(
            session, module_key, C.FIELD_TARGET, "目标值", None, value_type="number", direction=None,
            owner_key=C.SYSTEM_OWNER_KEY,
        )


# ------------------------------------------------------------------ 平台结构（外部接口样例）
def platform_structure_payload() -> dict:
    suspension_rows = [
        {"category": "前悬架", "suspensionType": "麦弗逊", "suspensionScheme": "单球头麦弗逊", "trackWidth": "1560"},
        {"category": "后悬架", "suspensionType": "双横臂", "suspensionScheme": "上单下双球头双横臂", "trackWidth": "1580"},
    ]
    powertrain_rows = [
        {"category": "前动力总成", "ptName": "电驱A", "ptType": "电驱", "mountType": "三点式"},
        {"category": "后动力总成", "ptName": "电驱B", "ptType": "电驱", "mountType": "四点式"},
    ]
    damper_rows = [{"damperType": "被动减振器", "damperNote": "单阀"}, {"damperType": "主动减振器", "damperNote": "双阀 CDC"}]
    spring_rows = [
        {"springType": "前弹簧", "metric": "刚度", "unit": "N/mm", "value": 28},
        {"springType": "后弹簧", "metric": "刚度", "unit": "N/mm", "value": 32},
    ]
    tire_rows = [
        {"position": "前轮", "name": "Primacy 4", "spec": "245/45 R19"},
        {"position": "后轮", "name": "Primacy 4", "spec": "245/45 R19"},
    ]

    bushing_rows = [
        {
            "category": "前悬架",
            "suspensionScheme": "单球头麦弗逊",
            "code": "FLCA_F",
            "name": "下摆臂前衬套",
            "supplier": "BOGE",
            "hydraulic": False,
            "bearing": True,
            "comfort": True,
            "designLimit": True,
            "linearLength": 8,
            "legendCount": 2,
        },
        {
            "category": "前悬架",
            "suspensionScheme": "单球头麦弗逊",
            "code": "FLCA_R",
            "name": "下摆臂后衬套",
            "supplier": "BOGE",
            "hydraulic": False,
            "bearing": False,
            "comfort": True,
            "designLimit": True,
            "linearLength": 6,
            "legendCount": 2,
        },
        {
            "category": "后悬架",
            "suspensionScheme": "上单下双球头双横臂",
            "code": "RLCA_I",
            "name": "下后控制臂内衬套",
            "supplier": "ZF",
            "hydraulic": False,
            "bearing": True,
            "comfort": True,
            "designLimit": False,
            "linearLength": 5,
            "legendCount": 1,
        },
    ]
    stiffness_rows = []
    for bushing in bushing_rows:
        for label, note in (("静刚度", "X/Y/Z 三向"), ("动刚度", "0.1mm 振幅")):
            stiffness_rows.append(
                {
                    "bushingCode": bushing["code"],
                    "bushingName": bushing["name"],
                    "label": label,
                    "directionNote": note,
                }
            )

    hardpoint_rows = [
        {"category": "前悬架", "suspensionScheme": "单球头麦弗逊", "code": "LCA_F", "name": "下摆臂前点"},
        {"category": "前悬架", "suspensionScheme": "单球头麦弗逊", "code": "LCA_R", "name": "下摆臂后点"},
        {"category": "前悬架", "suspensionScheme": "单球头麦弗逊", "code": "WC", "name": "轮心"},
    ]
    subframe_rows = [
        {"category": "前悬架", "suspensionScheme": "单球头麦弗逊", "mountType": "下摆臂前安装点", "indexName": "下摆臂前安装点"},
        {"category": "前悬架", "suspensionScheme": "单球头麦弗逊", "mountType": "转向器安装点", "indexName": "转向器安装点"},
    ]

    return {
        "schemaVersion": "2.0",
        "generatedAt": "2026-12-14 16:10:48",
        "moduleCatalog": [
            {
                "moduleKey": "bushingStiffness",
                "fields": [{"key": key, "label": f"{key.upper()} 向", "unit": "N/mm"} for key in BUS_KEYS],
            },
            {
                "moduleKey": "hardpoint",
                "fields": [{"key": key, "label": key.upper(), "unit": "mm"} for key in HARDPOINT_AXES],
            },
            {
                "moduleKey": "subframeMountStiffness",
                "fields": [{"key": key, "label": f"{key.upper()} 向", "unit": "N/mm"} for key in HARDPOINT_AXES],
            },
        ],
        "platformCount": 1,
        "platformList": [
            {
                "platformId": 1,
                "platformName": "FEA",
                "platformType": "纯电",
                "hasHighLow": False,
                "suspensionRowCount": 2,
                "powertrainRowCount": 2,
                "suspensionSchemes": ["前悬架 · 单球头麦弗逊", "后悬架 · 上单下双球头双横臂"],
                "powertrainSchemes": ["前动力总成 · 电驱A", "后动力总成 · 电驱B"],
            }
        ],
        "platformDetails": {
            "1": {
                "platformId": 1,
                "platformName": "FEA",
                "modules": {
                    "suspension": {"moduleKey": "suspension", "rows": suspension_rows},
                    "powertrain": {"moduleKey": "powertrain", "rows": powertrain_rows},
                    "damper": {"moduleKey": "damper", "rows": damper_rows},
                    "spring": {"moduleKey": "spring", "rows": spring_rows},
                    "tire": {"moduleKey": "tire", "rows": tire_rows},
                    "bushing": {"moduleKey": "bushing", "rows": bushing_rows},
                    "bushingStiffness": {"moduleKey": "bushingStiffness", "rows": stiffness_rows},
                    "hardpoint": {"moduleKey": "hardpoint", "rows": hardpoint_rows},
                    "subframeMountStiffness": {"moduleKey": "subframeMountStiffness", "rows": subframe_rows},
                },
            }
        },
    }


# ------------------------------------------------------------------ 示例项目
def _seed_demo_project(session: Session, platform: Platform) -> None:
    actor = session.execute(select(UserAccount).where(UserAccount.employee_no == "10000")).scalar_one()
    project = Project(
        id=new_id(), code="VD-PJ-001", name="FEA 平台首款车型", platform_id=platform.id, owner_id=actor.id
    )
    session.add(project)
    session.flush()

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
        {
            "brand_code": "wangchao",
            "series": "汉",
            "is_export": False,
            "sales_region": "中国",
            "product_director": "张总",
            "rd_manager": "李工",
            "project_manager": "王工",
            "perf_manager": "赵工",
            "project_type": "I",
            "driving_style": "运动为主、兼顾舒适",
            "market_position": "A",
            "perf_improve_flag": True,
            "background": "平台首款车型，底盘与调校全流程开发。",
        },
        directions=["handling", "comfort"],
    )
    ps.init_project_structure(session, project, draft.id, ["E1", "E2"])

    subs = list(
        session.execute(select(SubProject).where(SubProject.project_id == project.id).order_by(SubProject.seq)).scalars()
    )
    # 悬架方案从平台结构行派生（v2 不建 platform_scheme 表）
    schemes = st.derive_schemes(session, platform.id, domain="suspension")
    front = next((s for s in schemes if s["category"] == "前悬架"), None)
    rear = next((s for s in schemes if s["category"] == "后悬架"), None)

    for idx, sub in enumerate(subs):
        ps.upsert_sub_project_profile(
            session,
            draft.id,
            sub.id,
            {"front_scheme_id": front["id"] if front else None, "rear_scheme_id": rear["id"] if rear else None},
        )
        ps.upsert_vehicle_param(
            session,
            draft.id,
            sub.id,
            {
                "wheelbase_mm": Decimal("2920"),
                "track_width_text": "1560±10mm",
                "front_axle_load_half_kg": Decimal("880") + idx * 10,
                "rear_axle_load_half_kg": Decimal("830") + idx * 10,
                "design_mass_half_kg": Decimal("1710") + idx * 20,
                "front_axle_ratio_pct": Decimal("51.46"),
                "cg_height_mm": Decimal("520") + idx * 5,
                "cg_y_mm": Decimal("2.5"),
                "inertia_iyy": Decimal("2450000"),
                "inertia_izz": Decimal("1980000"),
                "ydi": Decimal("0.92"),
                "pdi": Decimal("0.88"),
                "steering_supplier": "BYD 转向",
                "steering_type": "DP-EPS",
                "rear_steer_supplier": "无",
                "rear_steer_type": "无",
                "energy_type": "纯电",
                "drive_type": "四驱",
                "accel_0_100_s": Decimal("3.9"),
                "ev_range_km": Decimal("605"),
                "mount_layout_front": "三点式",
                "mount_type_front": "液压",
                "hydraulic_mount_pos_front": "左前、右前",
                "mount_layout_rear": "四点式",
                "mount_type_rear": "橡胶",
            },
        )

    sub1 = subs[0]

    # 车型部件配置：引用平台结构行（减振器 / 弹簧 / 轮胎），不是写死三列
    def part_rows(module_key: str) -> list:
        return list(
            session.execute(
                select(StructureRow)
                .where(StructureRow.owner_key == platform.id, StructureRow.module_key == module_key)
                .order_by(StructureRow.sort_no)
            ).scalars()
        )

    damper_types = st.derive_damper_types(session, platform.id)
    damper_rows_db = {((r.attrs or {}).get("damperType")): r for r in part_rows("damper")}
    spring_rows_db = {((r.attrs or {}).get("springType")): r for r in part_rows("spring")}
    tire_rows_db = {((r.attrs or {}).get("position")): r for r in part_rows("tire")}
    top_damper = damper_types[-1] if damper_types else None
    second_damper = damper_types[1] if len(damper_types) > 1 else (damper_types[0] if damper_types else None)
    pick = {
        subs[0].id: (top_damper, damper_rows_db),
        subs[1].id: (second_damper, damper_rows_db),
    }
    for sub in subs:
        damper_name, damper_map = pick[sub.id]
        chosen = [damper_map.get(damper_name), *spring_rows_db.values(), *tire_rows_db.values()]
        for seq, row in enumerate([r for r in chosen if r is not None]):
            session.add(
                VehiclePartChoice(
                    id=new_id(),
                    revision_id=draft.id,
                    sub_project_id=sub.id,
                    module_key=row.module_key,
                    row_id=row.id,
                    seq=seq,
                )
            )
    session.flush()
    ps.add_tuning_plan(
        session,
        draft.id,
        sub1.id,
        TuningPlanIn(
            domain="damper",
            seq=0,
            result_kind="new",
            logic_note="平台首款车型，阀系全新开发。",
            detail=TuningPlanDetailOut(
                damper_type=top_damper or "普通减振器", valve_type="双阀", valve_version="V1.0", supplier="BYD"
            ),
        ),
    )

    for sub, s0, sop in ((subs[0], date(2026, 3, 1), date(2027, 6, 1)), (subs[1], date(2026, 5, 1), date(2027, 9, 1))):
        for node, value in (("s0_trial", s0), ("sop", sop)):
            ps.update_milestone(session, draft.id, sub.id, node, state="date", date_value=value)

    session.flush()
    vs.publish(session, draft, "首发版", actor.id)
    vs.ensure_draft(session, C.SCOPE_PROJECT, project.id, actor.id)

    _seed_target_values(session, sub1, platform, actor.id)


def _seed_target_values(session: Session, sub: SubProject, platform: Platform, actor_id: str) -> None:
    rev = vs.require_draft(session, C.SCOPE_SUB_PROJECT, sub.id, "current")
    vehicles = list(session.execute(select(VehicleRef).order_by(VehicleRef.full_name)).scalars())
    # 按名字取，而不是按下标：中文按码点排序，"汉" 不一定是第 1 台
    base = next((v for v in vehicles if "比亚迪-汉" in v.full_name), vehicles[0])
    core = next((v for v in vehicles if "特斯拉" in v.full_name), vehicles[-1])

    pv.put_sources(
        session,
        rev.id,
        [
            SourceIn(role=C.ROLE_BASE, seq=1, vehicle_id=base.id),
            SourceIn(role=C.ROLE_CORE, seq=1, vehicle_id=core.id),
        ],
    )

    def row_id(module_key: str, row_key: str) -> str | None:
        row = session.execute(
            select(StructureRow).where(
                StructureRow.owner_key == C.SYSTEM_OWNER_KEY,
                StructureRow.module_key == module_key,
                StructureRow.row_key == row_key,
            )
        ).scalar_one_or_none()
        return row.id if row else None

    core_dim = f"{C.DIM_VEHICLE_PREFIX}{core.id}"
    items: list[CellIn] = []

    def add_system(module_key: str, code: str, form: str, lo, hi, text, core_value=None):
        rid = row_id(module_key, code)
        if rid is None:
            return
        items.append(
            CellIn(
                row_id=rid,
                field_key=C.FIELD_TARGET,
                dim_key=C.DIM_PROJECT,
                value_form=form,
                num_min=lo,
                num_max=hi,
                text_value=text,
            )
        )
        if core_value is not None:
            items.append(
                CellIn(
                    row_id=rid,
                    field_key=C.FIELD_TARGET,
                    dim_key=core_dim,
                    value_form="plain",
                    num_min=core_value,
                    num_max=core_value,
                    text_value=str(core_value),
                )
            )

    add_system(C.SYSTEM_MODULES[C.PANEL_SUBJ_L1], "subj_l1_comfort", "plain", 8.0, 8.0, "8.0", 7.5)
    add_system(C.SYSTEM_MODULES[C.PANEL_SUBJ_L1], "subj_l1_handling", "plain", 7.5, 7.5, "7.5", 7.6)
    add_system(C.SYSTEM_MODULES[C.PANEL_HANDLING], "handling_min_turning_diameter", "lte", None, 11.6, "≤11.6", 11.2)
    add_system(C.SYSTEM_MODULES[C.PANEL_HANDLING], "handling_roll_gradient_0_3g", "lte", None, 3.2, "≤3.2", 3.5)

    pv.write_cells(session, rev.id, items)

    # 平台驱动的模块：衬套静刚度（本项目 + 核心竞品）
    stiffness_rows = session.execute(
        select(StructureRow)
        .where(
            StructureRow.owner_key == platform.id,
            StructureRow.module_key == "bushingStiffness",
        )
        .order_by(StructureRow.sort_no)
    ).scalars()
    for row in stiffness_rows:
        if (row.attrs or {}).get("label") != "静刚度":
            continue
        pv.write_cells(
            session,
            rev.id,
            [
                CellIn(row_id=row.id, field_key="x", dim_key=C.DIM_PROJECT, value_form="plain", num_min=1200, num_max=1200, text_value="1200"),
                CellIn(row_id=row.id, field_key="x", dim_key=core_dim, value_form="plain", num_min=950, num_max=950, text_value="950"),
            ],
        )
        break

    published = vs.latest_published(session, C.SCOPE_PROJECT, sub.project_id)
    if published is not None:
        pv.pin_reference(session, rev.id, published.id)
    session.flush()

# ------------------------------------------------------------------ 平台开发（8 个页面共一条平台版本轨）
PLATFORM_VEHICLE_PARAMS = {
    "比亚迪-汉-2023-605KM尊贵型-LGXCE4CB1P0000001": {
        "wheelbase": 2920, "track_front": 1620, "front_overhang": 960, "rear_overhang": 1080,
        "front_axle_load": 1020, "rear_axle_load": 950, "curb_mass": 2020,
        "front_axle_ratio": 51.8, "cg_height": 540,
    },
    "特斯拉-Model 3-2022-后驱版-LRW3E7FA0NC000003": {
        "wheelbase": 2875, "track_front": 1580, "front_overhang": 880, "rear_overhang": 1055,
        "front_axle_load": 900, "rear_axle_load": 880, "curb_mass": 1760,
        "front_axle_ratio": 50.6, "cg_height": 505,
    },
    "大众-ID.4-2022-长续航版-LSVAA27C0N2000004": {
        "wheelbase": 2765, "track_front": 1585, "front_overhang": 855, "rear_overhang": 900,
        "front_axle_load": 980, "rear_axle_load": 1000, "curb_mass": 2020,
        "front_axle_ratio": 49.5, "cg_height": 560,
    },
    "比亚迪-宋PLUS-2023-DMi 110KM-LGXCE4CB1P0000005": {
        "wheelbase": 2765, "track_front": 1575, "front_overhang": 900, "rear_overhang": 960,
        "front_axle_load": 1010, "rear_axle_load": 970, "curb_mass": 1810,
        "front_axle_ratio": 51.0, "cg_height": 575,
    },
}


def _seed_platform_dev(session: Session, platform: Platform) -> None:
    """平台开发：基本信息 + 平台目标一份可点开的数据，不发布（演示体系文件未生成的预警）。"""
    actor = session.execute(select(UserAccount).where(UserAccount.employee_no == "10000")).scalar_one()

    for vehicle in session.execute(select(VehicleRef)).scalars():
        if vehicle.raw:
            continue
        vehicle.raw = {"params": PLATFORM_VEHICLE_PARAMS.get(vehicle.full_name, {})}
    session.flush()

    rev = Revision(
        id=new_id(),
        scope_type=C.SCOPE_PLATFORM,
        scope_id=platform.id,
        rev_no=1,
        status=C.REV_DRAFT,
        created_by=actor.id,
    )
    session.add(rev)
    session.flush()

    # ---- 基本信息：开发节点 / 团队 / 平台输入
    form_items = [
        ("platform-basic", "nodes", "platform_kickoff", "2025-09-01"),
        ("platform-basic", "nodes", "scheme_freeze", "2025-12-20"),
        ("platform-basic", "nodes", "a_data", "2026-03-15"),
        ("platform-basic", "nodes", "b_data", "2026-07-10"),
        ("platform-basic", "team", "platform_director", "陈总"),
        ("platform-basic", "team", "platform_rd_manager", "周工"),
        ("platform-basic", "team", "platform_vd_lead", "赵工"),
        ("platform-basic", "team", "chassis_platform_lead", "吴工"),
        ("platform-basic", "team", "chassis_platform_manager", "郑工"),
        ("platform-basic", "input", "input_file", "FEA 平台技术方案（V2.1）.pdf"),
        ("platform-basic", "input", "suspension_scheme", "前：单球头麦弗逊；后：上单下双球头双横臂"),
        ("platform-basic", "input", "powertrain_scheme", "前电驱 A 三点式悬置；后电驱 B 四点式悬置"),
        ("platform-basic", "input", "principle_modal", "整车一阶扭转 ≥ 38Hz，悬架模态避开发动机/电驱激励频段"),
        ("platform-basic", "input", "principle_handling", "以稳态响应线性度优先，侧倾梯度按舒适取向放宽 5%"),
        ("platform-basic", "input", "principle_comfort", "次级振动 RMS 不高于基础车，冲击余量保留 10%"),
    ]
    pv.write_form(
        session,
        rev.id,
        [
            FormValueIn(page_key=page, section_key=section, field_key=field, value_text=value)
            for page, section, field, value in form_items
        ],
        actor.id,
    )
    pv.write_form(
        session,
        rev.id,
        [
            FormValueIn(
                page_key="platform-basic",
                section_key="input",
                field_key="platform_scheme",
                value_text=pv.compose_platform_scheme(session, platform.id),
            )
        ],
        actor.id,
    )

    # ---- 平台目标：定位 + 车辆基本信息手填 7 项 + 目标值
    target_form = [
        ("position", "platform-target", "market_position", "A"),
        ("position", "platform-target", "position_note", "对标 Model 3，舒适不弱于汉，操控优于 ID.4"),
        ("position", "platform-target", "target_principle", "平台指标必填，项目指标可按阶段补；受控等级 A 的指标晋阶前必须确认"),
        ("vehicle_basic", "platform-target", "wheelbase", "2900"),
        ("vehicle_basic", "platform-target", "track_front", "1590"),
        ("vehicle_basic", "platform-target", "front_overhang", "905"),
        ("vehicle_basic", "platform-target", "rear_overhang", "1010"),
        ("vehicle_basic", "platform-target", "front_axle_load", "1005"),
        ("vehicle_basic", "platform-target", "rear_axle_load", "955"),
        ("vehicle_basic", "platform-target", "curb_mass", "1960"),
        ("vehicle_basic", "platform-target", "front_axle_ratio", "51.3"),
        ("vehicle_basic", "platform-target", "cg_height", "515"),
    ]
    pv.write_form(
        session,
        rev.id,
        [
            FormValueIn(page_key=page, section_key=section, field_key=field, value_text=value)
            for section, page, field, value in target_form
        ],
        actor.id,
    )

    vehicles = {v.full_name: v for v in session.execute(select(VehicleRef)).scalars()}
    base = vehicles.get("比亚迪-汉-2023-605KM尊贵型-LGXCE4CB1P0000001")
    core = vehicles.get("特斯拉-Model 3-2022-后驱版-LRW3E7FA0NC000003")
    market = vehicles.get("大众-ID.4-2022-长续航版-LSVAA27C0N2000004")
    other = vehicles.get("比亚迪-宋PLUS-2023-DMi 110KM-LGXCE4CB1P0000005")
    pv.put_sources(
        session,
        rev.id,
        [
            SourceIn(role=C.ROLE_BASE, seq=1, vehicle_id=base.id if base else None),
            SourceIn(role=C.ROLE_CORE, seq=1, vehicle_id=core.id if core else None),
            SourceIn(role=C.ROLE_MARKET, seq=1, vehicle_id=market.id if market else None),
            SourceIn(role=C.ROLE_OTHER, seq=1, vehicle_id=other.id if other else None),
        ],
    )

    def row(module_key: str, row_key: str):
        return session.execute(
            select(StructureRow).where(
                StructureRow.owner_key == C.SYSTEM_OWNER_KEY,
                StructureRow.module_key == module_key,
                StructureRow.row_key == row_key,
            )
        ).scalar_one_or_none()

    cells = []
    comfort = row(C.SYSTEM_MODULES[C.PANEL_SUBJ_L1], "subj_l1_comfort")
    handling = row(C.SYSTEM_MODULES[C.PANEL_SUBJ_L1], "subj_l1_handling")
    roll = row(C.SYSTEM_MODULES[C.PANEL_HANDLING], "handling_roll_gradient_0_3g")
    turn = row(C.SYSTEM_MODULES[C.PANEL_HANDLING], "handling_min_turning_diameter")
    for metric_row, platform_value, base_value, core_value in (
        (comfort, ("plain", "8.2"), ("plain", "7.8"), ("plain", "7.5")),
        (handling, ("plain", "7.8"), ("plain", "7.6"), ("plain", "7.9")),
    ):
        if metric_row is None:
            continue
        for dim, (form, num) in (
            (C.DIM_PLATFORM, platform_value),
            (f"vehicle:{base.id}" if base else None, base_value),
            (f"vehicle:{core.id}" if core else None, core_value),
        ):
            if not dim:
                continue
            cells.append(
                CellIn(row_id=metric_row.id, field_key=C.FIELD_TARGET, dim_key=dim, value_form=form, num_min=float(num), num_max=float(num))
            )
        cells.append(
            CellIn(row_id=metric_row.id, field_key=C.FIELD_CONTROL_LEVEL, dim_key=C.DIM_PLATFORM, value_form="text", text_value="A")
        )
        cells.append(
            CellIn(row_id=metric_row.id, field_key=C.FIELD_METRIC_SCOPE, dim_key=C.DIM_PLATFORM, value_form="text", text_value="platform_project")
        )
    if roll is not None:
        cells.append(CellIn(row_id=roll.id, field_key=C.FIELD_TARGET, dim_key=C.DIM_PLATFORM, value_form="lte", num_min=None, num_max=3.1))
        if core:
            cells.append(CellIn(row_id=roll.id, field_key=C.FIELD_TARGET, dim_key=f"vehicle:{core.id}", value_form="plain", num_min=3.5, num_max=3.5))
        cells.append(CellIn(row_id=roll.id, field_key=C.FIELD_CONTROL_LEVEL, dim_key=C.DIM_PLATFORM, value_form="text", text_value="A"))
        cells.append(CellIn(row_id=roll.id, field_key=C.FIELD_METRIC_SCOPE, dim_key=C.DIM_PLATFORM, value_form="text", text_value="platform"))
    if turn is not None:
        cells.append(CellIn(row_id=turn.id, field_key=C.FIELD_TARGET, dim_key=C.DIM_PLATFORM, value_form="lte", num_min=None, num_max=11.8))
        if core:
            cells.append(CellIn(row_id=turn.id, field_key=C.FIELD_TARGET, dim_key=f"vehicle:{core.id}", value_form="plain", num_min=11.6, num_max=11.6))
        cells.append(CellIn(row_id=turn.id, field_key=C.FIELD_CONTROL_LEVEL, dim_key=C.DIM_PLATFORM, value_form="text", text_value="B"))
        cells.append(CellIn(row_id=turn.id, field_key=C.FIELD_METRIC_SCOPE, dim_key=C.DIM_PLATFORM, value_form="text", text_value="platform"))
    pv.write_cells(session, rev.id, cells)
    session.flush()
