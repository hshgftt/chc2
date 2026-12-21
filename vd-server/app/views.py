"""页面配方（视图常量）。

页面只描述"摆哪些行、哪些列、能不能编辑、走不走判定"，不定义表结构。
换组件、调顺序、加一列、加一张表 = 改这个文件；指标加减 = 改结构层数据；
平台换了悬架方案 = 同步外部 JSON。三条路都不动数据库。

同一份引擎也用在平台驱动的模块上（衬套、硬点、副车架安装点刚度），
它们的行和字段来自外部接口，不在这里硬编码任何字段名。
"""

from __future__ import annotations

from app import constants as C

# ------------------------------------------------------------------ 目标定义
TARGET_DEFINITION = {
    "page_key": "target-definition",
    "title": "目标定义",
    "scope": C.SCOPE_SUB_PROJECT,
    "domains": ["target.definition"],
    "panels": [
        {
            "key": "vehicle_style",
            "label": "车型风格定义与市场定位",
            "layout": C.LAYOUT_SOURCES,
            "roles": [C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
        },
        {
            "key": "subj_l1",
            "label": C.PANEL_LABELS[C.PANEL_SUBJ_L1],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_SUBJ_L1],
            "judge": C.JUDGE_LACU,
            "roles": [C.ROLE_PROJECT, C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "editable_roles": [C.ROLE_PROJECT],
        },
        {
            "key": "subj_l2",
            "label": C.PANEL_LABELS[C.PANEL_SUBJ_L2],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_SUBJ_L2],
            "judge": C.JUDGE_LACU,
            "roles": [C.ROLE_PROJECT, C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "editable_roles": [C.ROLE_PROJECT],
        },
        {
            "key": "obj_ride",
            "label": C.PANEL_LABELS[C.PANEL_RIDE],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_RIDE],
            "judge": C.JUDGE_COMPETITIVENESS,
            "roles": [C.ROLE_PROJECT, C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "editable_roles": [C.ROLE_PROJECT],
            "bds": True,
        },
        {
            "key": "obj_handling",
            "label": C.PANEL_LABELS[C.PANEL_HANDLING],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_HANDLING],
            "judge": C.JUDGE_COMPETITIVENESS,
            "roles": [C.ROLE_PROJECT, C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "editable_roles": [C.ROLE_PROJECT],
            "bds": True,
        },
        {
            "key": "obj_steering",
            "label": C.PANEL_LABELS[C.PANEL_STEERING],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_STEERING],
            "judge": C.JUDGE_COMPETITIVENESS,
            "roles": [C.ROLE_PROJECT, C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "editable_roles": [C.ROLE_PROJECT],
            "bds": True,
        },
    ],
}

# ------------------------------------------------------------------ 平台模块（结构驱动）
# 目标定义页暂时不摆这些；先开一个同引擎的页面证明"加模块不改表、不改前端表结构"。
PLATFORM_MODULES = {
    "page_key": "platform-modules",
    "title": "平台模块（结构驱动）",
    "scope": C.SCOPE_SUB_PROJECT,
    "domains": ["target.modules"],
    "panels": [
        {
            "key": "bushing",
            "label": "衬套目标",
            "layout": C.LAYOUT_FIELD_BY_DIM,
            "module_key": "bushing",
            "roles": [C.ROLE_PROJECT, C.ROLE_CORE],
            "editable_roles": [C.ROLE_PROJECT],
        },
        {
            "key": "bushingStiffness",
            "label": "衬套刚度",
            "layout": C.LAYOUT_FIELD_BY_DIM,
            "module_key": "bushingStiffness",
            "roles": [C.ROLE_PROJECT],
            "editable_roles": [C.ROLE_PROJECT],
        },
        {
            "key": "hardpoint",
            "label": "基础硬点",
            "layout": C.LAYOUT_FIELD_BY_DIM,
            "module_key": "hardpoint",
            "roles": [C.ROLE_PROJECT],
            "editable_roles": [C.ROLE_PROJECT],
        },
        {
            "key": "subframeMountStiffness",
            "label": "副车架安装点刚度",
            "layout": C.LAYOUT_FIELD_BY_DIM,
            "module_key": "subframeMountStiffness",
            "roles": [C.ROLE_PROJECT],
            "editable_roles": [C.ROLE_PROJECT],
        },
    ],
}

VIEWS = {
    TARGET_DEFINITION["page_key"]: TARGET_DEFINITION,
    PLATFORM_MODULES["page_key"]: PLATFORM_MODULES,
}


# ================================================================== 平台开发
# 平台下 8 个页面共用一条平台版本轨。页面配方只描述"摆什么、能不能填"，
# 字段清单写在字段元数据里（form 面板），指标行来自结构层，都不进表结构。

def _form_panel(
    key: str,
    label: str,
    section_key: str,
    fields: list[dict],
    hint: str | None = None,
    form_key: str | None = None,
) -> dict:
    """表单面板：form_key 是值层逻辑域（form_value 的 form_key），与页面解耦。"""
    return {
        "key": key,
        "label": label,
        "layout": C.LAYOUT_FORM,
        "section_key": section_key,
        "form_key": form_key or f"platform.{key}",
        "form_fields": fields,
        "hint": hint,
    }


def _text(field_key: str, label: str, *, form: str = "text", unit: str | None = None, options: list | None = None, readonly: bool = False, placeholder: str | None = None) -> dict:
    return {
        "field_key": field_key,
        "label": label,
        "form": form,
        "unit": unit,
        "options": options or [],
        "readonly": readonly,
        "placeholder": placeholder,
    }


PLATFORM_BASIC = {
    "page_key": "platform-basic",
    "title": "基本信息",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": True,
    "domains": ["platform.basic"],
    "upgrade_only": True,
    "panels": [
        _form_panel(
            "nodes",
            "开发节点",
            "nodes",
            [_text(code, name, form="date") for code, name in C.PLATFORM_NODES],
            hint="平台晋阶节点。信息变更只能升版，不能直接改。",
            form_key="platform.basic",
        ),
        _form_panel(
            "team",
            "开发团队",
            "team",
            [_text(code, name) for code, name in C.PLATFORM_TEAM_ROLES],
            form_key="platform.basic",
        ),
        _form_panel(
            "input",
            "平台输入信息",
            "input",
            [
                _text("input_file", "输入文件", form="textarea", placeholder="文件清单或链接，附件后续接上传"),
                _text("suspension_scheme", "悬架方案", form="textarea", placeholder="前/后悬架型式与方案，可由结构接口带入"),
                _text("powertrain_scheme", "动力总成方案", form="textarea", placeholder="动力总成型式与悬置方案"),
                _text("platform_scheme", "平台方案", form="textarea", readonly=True, placeholder="由「悬架方案 + 动力总成方案」自动生成"),
                _text("principle_modal", "模态设计原则", form="textarea", placeholder="平台方案的模态设计原则"),
                _text("principle_handling", "操控性能设计原则", form="textarea"),
                _text("principle_comfort", "舒适性能设计原则", form="textarea"),
            ],
            hint="平台方案由悬架方案与动力总成方案自动生成；三项原则会据此生成基础/拓展性能仿真方案。",
            form_key="platform.basic",
        ),
        {
            "key": "sources",
            "label": "参考车型",
            "layout": C.LAYOUT_SOURCES,
            "roles": [C.ROLE_BASE, C.ROLE_BASE_OTHER, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "hint": "其它参考车仅在页面显示，不导出到体系文件。",
        },
    ],
}

# 平台目标页每行的治理两列：受控等级、指标类型
_GOVERNANCE_COLUMNS = [
    {
        "field_key": C.FIELD_CONTROL_LEVEL,
        "label": "受控等级",
        "form": "select",
        "options": [{"value": v, "label": v} for v in C.CONTROL_LEVELS],
        "dim_key": C.DIM_PLATFORM,
    },
    {
        "field_key": C.FIELD_METRIC_SCOPE,
        "label": "指标类型",
        "form": "select",
        "options": [{"value": v, "label": n} for v, n in C.METRIC_SCOPES],
        "dim_key": C.DIM_PLATFORM,
    },
]

_PLATFORM_TARGET_ROLES = [C.ROLE_PLATFORM, C.ROLE_BASE, C.ROLE_BASE_OTHER, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER]

PLATFORM_TARGET = {
    "page_key": "platform-target",
    "title": "平台目标",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": True,
    "domains": ["platform.target.position", "platform.target.vehicle_basic", "target.platform.metrics"],
    "panels": [
        _form_panel(
            "position",
            "平台性能定位与目标定义原则",
            "position",
            [
                _text("market_position", "平台性能定位", form="select", options=[{"value": v, "label": v} for v in C.MARKET_POSITIONS]),
                _text("position_note", "平台性能定位说明", form="textarea"),
                _text("target_principle", "目标定义原则", form="textarea", placeholder="基于平台设定原则与减振器方案确定目标口径"),
            ],
            hint="目标由「平台设定原则 + 减振器方案」自动生成；填入后自动判断竞争力。",
            form_key="platform.target.position",
        ),
        {
            "key": "vehicle_basic",
            "label": "车辆基本信息（平台方案 vs 竞品）",
            "layout": C.LAYOUT_VEHICLE_COMPARE,
            "form_key": "platform.target.vehicle_basic",
            "form_section": "vehicle_basic",
            "roles": [C.ROLE_PLATFORM, C.ROLE_BASE, C.ROLE_CORE, C.ROLE_MARKET, C.ROLE_OTHER],
            "compare_metrics": [
                {"key": "wheelbase", "label": "轴距", "unit": "mm", "better": "none"},
                {"key": "track_front", "label": "前轮距", "unit": "mm", "better": "none"},
                {"key": "front_overhang", "label": "前悬", "unit": "mm", "better": "none"},
                {"key": "rear_overhang", "label": "后悬", "unit": "mm", "better": "none"},
                {"key": "front_axle_load", "label": "前轴荷(半载)", "unit": "kg", "better": "none"},
                {"key": "rear_axle_load", "label": "后轴荷(半载)", "unit": "kg", "better": "none"},
                {"key": "curb_mass", "label": "整备质量", "unit": "kg", "better": "min"},
                {"key": "front_axle_ratio", "label": "前轴荷占比", "unit": "%", "better": "balance"},
                {"key": "cg_height", "label": "质心高", "unit": "mm", "better": "min"},
            ],
            "hint": "平台方案列由本页手填（前悬/后悬/轴荷/总质量/质心高），竞品列来自车型库；最后一列给出优劣势判断。",
        },
        {
            "key": "subj_l1",
            "label": C.PANEL_LABELS[C.PANEL_SUBJ_L1],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_SUBJ_L1],
            "judge": C.JUDGE_LACU,
            "roles": _PLATFORM_TARGET_ROLES,
            "editable_roles": [C.ROLE_PLATFORM],
            "row_columns": _GOVERNANCE_COLUMNS,
        },
        {
            "key": "obj_ride",
            "label": C.PANEL_LABELS[C.PANEL_RIDE],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_RIDE],
            "judge": C.JUDGE_COMPETITIVENESS,
            "roles": _PLATFORM_TARGET_ROLES,
            "editable_roles": [C.ROLE_PLATFORM],
            "row_columns": _GOVERNANCE_COLUMNS,
        },
        {
            "key": "obj_handling",
            "label": C.PANEL_LABELS[C.PANEL_HANDLING],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_HANDLING],
            "judge": C.JUDGE_COMPETITIVENESS,
            "roles": _PLATFORM_TARGET_ROLES,
            "editable_roles": [C.ROLE_PLATFORM],
            "row_columns": _GOVERNANCE_COLUMNS,
        },
        {
            "key": "obj_steering",
            "label": C.PANEL_LABELS[C.PANEL_STEERING],
            "layout": C.LAYOUT_METRIC_BY_DIM,
            "module_key": C.SYSTEM_MODULES[C.PANEL_STEERING],
            "judge": C.JUDGE_COMPETITIVENESS,
            "roles": _PLATFORM_TARGET_ROLES,
            "editable_roles": [C.ROLE_PLATFORM],
            "row_columns": _GOVERNANCE_COLUMNS,
        },
    ],
}


def _parts_panel(module_key: str, label: str | None = None) -> dict:
    return {
        "key": f"parts_{module_key}",
        "label": label or module_key,
        "layout": C.LAYOUT_FIELD_BY_DIM,
        "module_key": module_key,
        "roles": [C.ROLE_PLATFORM, C.ROLE_BASE, C.ROLE_CORE],
        "editable_roles": [C.ROLE_PLATFORM],
        "row_columns": [
            {"field_key": C.FIELD_EVIDENCE, "label": "达成情况截图", "form": "text", "dim_key": C.DIM_PLATFORM},
            {
                "field_key": C.FIELD_CONFIRMED,
                "label": "主管确认",
                "form": "select",
                "options": [
                    {"value": "yes", "label": "已确认达成"},
                    {"value": "no", "label": "未达成"},
                    {"value": "pending", "label": "待确认"},
                ],
                "dim_key": C.DIM_PLATFORM,
            },
        ],
    }


PLATFORM_SYSTEM_PARTS = {
    "page_key": "platform-system-parts",
    "title": "系统&零部件性能目标",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": True,
    "domains": ["platform.system_parts"],
    "panels": [
        _parts_panel("kc", "悬架K&C特性"),
        _parts_panel("rigidModal", "刚体模态"),
        _parts_panel("wheelAlignment", "四轮定位参数"),
        _parts_panel("body", "车身系统指标"),
        _parts_panel("seat", "内外饰/座椅指标"),
        *[
            _parts_panel(module_key, f"零部件 · {label}")
            for module_key, label in C.PARTS_MODULES
            if module_key in {"spring", "stabilizer", "damper", "bumpStop", "bushing", "bushingStiffness", "bushingParam", "bushingHydraulic", "ballJointTorque", "subframeMountStiffness", "unsprungMass", "structuralStiffness", "hardpoint", "ptMountHardpoint"}
        ],
    ],
}


def _sim_panel(key: str, label: str, section_key: str, extra: list[dict] | None = None) -> dict:
    fields = [
        _text("scheme", "仿真方案", form="textarea", placeholder="由平台方案自动生成，可补充说明"),
        _text("decompose", "分解方式", form="select", options=[
            {"value": "single", "label": "不分解，出一份"},
            {"value": "hl", "label": "按高低车分解"},
            {"value": "track", "label": "按轮距分解"},
            {"value": "damper", "label": "按减振器配置分解"},
        ]),
        _text("result", "仿真结果导入", form="textarea", placeholder="Adams 结果处理后填入；接接口后走上传解析"),
        _text("verdict", "合规性判断", form="textarea", placeholder="超限项与结论"),
    ]
    return _form_panel(key, label, section_key, fields + (extra or []), form_key=f"platform.sim.{key}")


PLATFORM_SIM_BASIC = {
    "page_key": "platform-sim-basic",
    "title": "基础性能仿真设计",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": False,
    "domains": [f"platform.sim.{key}" for key, _label in C.SIM_BASIC_GROUPS],
    "panels": [
        _sim_panel(key, label, key) for key, label in C.SIM_BASIC_GROUPS
    ],
}

PLATFORM_SIM_EXT = {
    "page_key": "platform-sim-ext",
    "title": "拓展性能仿真设计",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": False,
    "domains": [f"platform.sim.{key}" for key, _label in C.SIM_EXT_GROUPS],
    "panels": [
        _sim_panel(key, label, key) for key, label in C.SIM_EXT_GROUPS
    ],
}

PLATFORM_VIRTUAL_TUNING = {
    "page_key": "platform-virtual-tuning",
    "title": "虚拟调校",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": False,
    "domains": [],
    "panels": [
        {
            "key": "virtual_tuning",
            "label": "虚拟调校",
            "layout": C.LAYOUT_PLACEHOLDER,
            "hint": "需求原文只有标题，具体内容待补充；这里先留入口，等口径确定后按同一套配方加面板。",
        }
    ],
}

PLATFORM_REAL_VEHICLE = {
    "page_key": "platform-real-vehicle",
    "title": "实车验证",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": False,
    "domains": [],
    "panels": [
        {
            "key": "real_vehicle",
            "label": "实车验证",
            "layout": C.LAYOUT_PLACEHOLDER,
            "hint": "按需求保留入口，暂不开发具体内容。",
        }
    ],
}

PLATFORM_DOCS = {
    "page_key": "platform-docs",
    "title": "体系文件",
    "scope": C.SCOPE_PLATFORM,
    "own_sources": False,
    "domains": [],
    "panels": [
        {
            "key": "docs",
            "label": "体系文件（按最新版本导出/自动生成）",
            "layout": C.LAYOUT_DOCS,
            "doc_items": [{"code": code, "label": label, "source_page": src} for code, label, src in C.DOC_ITEMS],
        }
    ],
}

PLATFORM_VIEWS = {
    view["page_key"]: view
    for view in (
        PLATFORM_BASIC,
        PLATFORM_TARGET,
        PLATFORM_SYSTEM_PARTS,
        PLATFORM_SIM_BASIC,
        PLATFORM_SIM_EXT,
        PLATFORM_VIRTUAL_TUNING,
        PLATFORM_REAL_VEHICLE,
        PLATFORM_DOCS,
    )
}
VIEWS.update(PLATFORM_VIEWS)


def get_view(page_key: str) -> dict:
    if page_key not in VIEWS:
        raise LookupError(f"未定义的页面: {page_key}")
    return VIEWS[page_key]


def scope_domains(scope_type: str) -> list[str]:
    """某类作用域下所有页面声明的业务域（用于「按作用域」授权的鉴权口径）。"""
    domains: list[str] = []
    for view in VIEWS.values():
        if view.get("scope") != scope_type:
            continue
        for domain in view.get("domains") or []:
            if domain not in domains:
                domains.append(domain)
    return domains


def form_key_for(page_key: str, section_key: str | None) -> str:
    """把前端按 (page_key, section_key) 提交的表单翻译成值层逻辑域 form_key。"""
    section = section_key or ""
    view = VIEWS.get(page_key)
    if view is not None:
        for panel in view["panels"]:
            layout = panel.get("layout")
            if layout == C.LAYOUT_FORM and (panel.get("section_key") or "") == section:
                return panel.get("form_key") or f"{page_key}.{panel['key']}"
            if layout == C.LAYOUT_VEHICLE_COMPARE and section == (panel.get("form_section") or "vehicle_basic"):
                return panel.get("form_key") or f"{page_key}.{panel['key']}"
    return f"{page_key}.{section}" if section else page_key


def expand_columns(panel: dict, sources: list[dict]) -> list[dict]:
    """把面板的 roles 展开成实际列。列的排序规则与原 metricTypeOrder 一致。"""
    columns: list[dict] = []
    roles = panel.get("roles") or []

    if C.ROLE_PLATFORM in roles:
        columns.append(
            {
                "dim_key": C.DIM_PLATFORM,
                "label": "本平台",
                "role": C.ROLE_PLATFORM,
                "sort_no": 0,
                "readonly": C.ROLE_PLATFORM not in (panel.get("editable_roles") or []),
            }
        )

    if C.ROLE_PROJECT in roles:
        columns.append(
            {
                "dim_key": C.DIM_PROJECT,
                "label": "本项目",
                "role": C.ROLE_PROJECT,
                "sort_no": 0,
                "readonly": C.ROLE_PROJECT not in (panel.get("editable_roles") or []),
            }
        )

    for src in sources:
        if src["role"] not in roles:
            continue
        base_label = C.ROLE_LABELS.get(src["role"], src["role"])
        label = src.get("label") or (base_label if src["seq"] <= 1 else f"{base_label}{src['seq']}")
        columns.append(
            {
                "dim_key": f"{C.DIM_VEHICLE_PREFIX}{src['vehicle_id'] or src['source_id']}",
                "source_id": src["source_id"],
                "label": label,
                "role": src["role"],
                "sort_no": int(C.ROLE_SORT.get(src["role"], 4) * 100) + src["seq"],
                "readonly": src["role"] not in (panel.get("editable_roles") or []),
            }
        )

    if panel.get("bds"):
        columns.append({"dim_key": C.DIM_BDS, "label": "BDS", "role": None, "sort_no": 500, "readonly": True})

    for idx, stage in enumerate(panel.get("stages") or []):
        columns.append(
            {
                "dim_key": f"{C.DIM_STAGE_PREFIX}{stage}",
                "label": C.STAGE_LABELS.get(stage, stage),
                "role": None,
                "stage_code": stage,
                "sort_no": 900 + idx,
                "readonly": True,
            }
        )

    columns.sort(key=lambda c: c["sort_no"])
    return columns