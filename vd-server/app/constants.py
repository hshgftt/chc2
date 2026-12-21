"""体系常量：阶段、阶段事项、节点、面板。

这些是"体系常量"（不随平台、项目变化），集中在这里而不是散落到前端 ts 里，
数据库只存 code，展示名由后端下发给前端。
"""

from __future__ import annotations

# ---------------------------------------------------------------- 版本作用域
SCOPE_PLATFORM = "platform"      # 平台开发：按平台一条版本轨，平台下 8 个页面共享
SCOPE_PROJECT = "project"        # 开发策划：整页一条版本轨（主表 + 全部子项目）
SCOPE_SUB_PROJECT = "sub_project"  # 目标定义：按子项目一条版本轨

SCOPE_LABELS = {
    SCOPE_PLATFORM: "平台开发",
    SCOPE_PROJECT: "开发策划",
    SCOPE_SUB_PROJECT: "目标定义",
}

REV_DRAFT = "draft"
REV_PENDING_REVIEW = "pending_review"  # 二期审批流用；一期只保留状态位与部分唯一索引
REV_PUBLISHED = "published"
# 不再存 superseded：同一 scope 下 rev_no 最大的 published 即当前生效版，其余按 rev_no 视为历史版

# ---------------------------------------------------------------- 逻辑域（form_value / form_row 的 form_key）
# 页面只是视图配方：页面引用逻辑域，不按页面建表。
DOMAIN_PROJECT_PROFILE = "project.profile"      # 开发策划 - 项目级 22 字段（sub_key=''）
DOMAIN_SUB_PROJECT = "planning.sub_project"     # 子项目 - 前后悬架方案（sub_key=sub_project.id）
DOMAIN_VEHICLE_PARAM = "planning.vehicle_param"  # 整车参数及配置（sub_key=sub_project.id）
DOMAIN_TUNING = "planning.tuning"               # 调校策划行（form_row，sub_key=sub_project.id）
DOMAIN_CHECKLIST = "planning.checklist"         # 工作阶段 / 进程管控清单（form_row）
DOMAIN_MILESTONE = "planning.milestone"         # 项目节点（form_row，row_key=sub_project.id）
DOMAIN_FILE = "planning.file"                   # 支撑文件（form_row）

# ---------------------------------------------------------------- 品牌（常量，不建表）
BRANDS = [
    ("wangchao", "王朝"),
    ("haiyang", "海洋"),
    ("tengshi", "腾势"),
    ("yangwang", "仰望"),
    ("fangchengbao", "方程豹"),
]
BRAND_NAMES = dict(BRANDS)

# ---------------------------------------------------------------- 目标面板
PANEL_SUBJ_L1 = "subj_l1"
PANEL_SUBJ_L2 = "subj_l2"
PANEL_RIDE = "obj_ride"
PANEL_HANDLING = "obj_handling"
PANEL_STEERING = "obj_steering"

PANEL_LABELS = {
    PANEL_SUBJ_L1: "主观一级目标",
    PANEL_SUBJ_L2: "主观二级目标",
    PANEL_RIDE: "平顺性客观目标",
    PANEL_HANDLING: "操稳客观目标",
    PANEL_STEERING: "转向客观目标",
}
PANEL_ORDER = [PANEL_SUBJ_L1, PANEL_SUBJ_L2, PANEL_RIDE, PANEL_HANDLING, PANEL_STEERING]

# 主观面板走 LACU 判定，客观面板走竞争力判定
SUBJECTIVE_PANELS = {PANEL_SUBJ_L1, PANEL_SUBJ_L2}
OBJECTIVE_PANELS = {PANEL_RIDE, PANEL_HANDLING, PANEL_STEERING}

# ---------------------------------------------------------------- 结构层目录来源
CATALOG_PLATFORM = "platform"   # 来自平台结构接口，行随悬架方案/减振器类型变化
CATALOG_SYSTEM = "system"       # 体系常量，行固定（主客观指标）
CATALOG_LOCAL = "local"         # 本地补录
SYSTEM_OWNER_KEY = "__system__"

# 体系常量模块：与面板一一对应，行 key 就是指标 code
SYSTEM_MODULES = {
    PANEL_SUBJ_L1: "sys_subj_l1",
    PANEL_SUBJ_L2: "sys_subj_l2",
    PANEL_RIDE: "sys_obj_ride",
    PANEL_HANDLING: "sys_obj_handling",
    PANEL_STEERING: "sys_obj_steering",
}

# ---------------------------------------------------------------- 维度（列）
# 值表的 dim_key 约定，与视图常量里生成的列一一对应
DIM_PLATFORM = "platform"        # 平台目标页的「本平台方案」列
DIM_PROJECT = "project"
DIM_BDS = "bds"
DIM_STAGE_PREFIX = "stage:"
DIM_VEHICLE_PREFIX = "vehicle:"

# 目标值字段：体系常量行只有一个字段，就叫 target
FIELD_TARGET = "target"
# 指标治理字段（平台目标页「受控等级 / 指标类型」两列，按行存、按平台一列）
FIELD_CONTROL_LEVEL = "control_level"
FIELD_METRIC_SCOPE = "metric_scope"
# 系统&零部件目标页：达成情况截图 + 平台主管确认
FIELD_EVIDENCE = "evidence"
FIELD_CONFIRMED = "confirmed"

# 视图面板布局
LAYOUT_METRIC_BY_DIM = "metric_by_dim"  # 行=指标，列=维度（客观三张表）
LAYOUT_FIELD_BY_DIM = "field_by_dim"    # 行=实例，列=字段×维度（衬套/硬点这类）
LAYOUT_SOURCES = "sources"              # 车型来源面板
LAYOUT_FORM = "form"                    # 表单页（基本信息 / 设计原则 / 仿真方案）
LAYOUT_VEHICLE_COMPARE = "vehicle_compare"  # 平台方案 vs 竞品 的整车信息对比
LAYOUT_DOCS = "docs"                    # 体系文件清单（按最新版本生成，不存内容）
LAYOUT_PLACEHOLDER = "placeholder"       # 保留入口，暂不开发

JUDGE_NONE = None
JUDGE_COMPETITIVENESS = "competitiveness"
JUDGE_LACU = "lacu"

# ---------------------------------------------------------------- 目标值形式
# plain      纯数值               num_min = num_max = 值
# lte        ≤ x                  num_max = x
# gte        ≥ x                  num_min = x
# pm         x±y                  num_min = x-y, num_max = x+y
# range      区间 [a,b] / (a,b]   num_min = a, num_max = b
# formula_gte y=(ax+b)±c, y>=d    num_min = max(ax+b-c, d), num_max = ax+b+c
# text       纯文本（不参与比较）
FORM_PLAIN = "plain"
FORM_LTE = "lte"
FORM_GTE = "gte"
FORM_PM = "pm"
FORM_RANGE_LO = "range_lo_open"    # (a, b]
FORM_RANGE_HI = "range_hi_open"    # [a, b)
FORM_RANGE_CLOSED = "range_closed"  # [a, b]
FORM_FORMULA_GTE = "formula_gte"
FORM_TEXT = "text"

# ---------------------------------------------------------------- 阶段
# 目标定义/目标分解/验收页的列，按阶段取值
STAGES = [
    ("n_sim", "N版仿真值"),
    ("b_sim", "B版仿真值"),
    ("s0", "S0实测值"),
    ("s1", "S1实测值"),
    ("s2", "S2实测值"),
    ("s3", "S3实测值"),
    ("p", "P阶段实测值"),
    ("d", "D状态实测值"),
    ("sop", "SOP实测值"),
    ("vt", "虚拟调校值"),
    ("tire_out", "轮胎调校输出"),
    ("s0_tuned", "S0调校后"),
    ("s1_tuned", "S1调校后"),
    ("s2_tuned", "S2调校后"),
    ("s3_tuned", "S3调校后"),
    ("p_tuned", "P阶段调校后"),
]
STAGE_LABELS = dict(STAGES)

# ---------------------------------------------------------------- 列角色（决定列顺序与竞争力口径）
ROLE_PLATFORM = "platform"       # 平台目标页的「本平台方案」列
ROLE_PROJECT = "project"
ROLE_BASE = "base"
ROLE_BASE_OTHER = "base_other"
ROLE_CORE = "core"
ROLE_MARKET = "market"
ROLE_OTHER = "other"

# 对应原 metricTypeOrder.ts：本项目 0 / 基础车 1 / 其他基础车 1.5 / 核心竞品 2 / 市场 3 / 其他 4 / BDS 5 / 阶段 90
ROLE_SORT = {
    ROLE_PLATFORM: 0,
    ROLE_PROJECT: 0,
    ROLE_BASE: 1,
    ROLE_BASE_OTHER: 1.5,
    ROLE_CORE: 2,
    ROLE_MARKET: 3,
    ROLE_OTHER: 4,
}
ROLE_LABELS = {
    ROLE_PLATFORM: "本平台",
    ROLE_PROJECT: "本项目",
    ROLE_BASE: "基础车",
    ROLE_BASE_OTHER: "其他基础车",
    ROLE_CORE: "核心竞品",
    ROLE_MARKET: "市场竞品",
    ROLE_OTHER: "其他竞品",
}
COLUMN_KIND_PROJECT = "project"
COLUMN_KIND_VEHICLE = "vehicle"
COLUMN_KIND_BDS = "bds"
COLUMN_KIND_STAGE = "stage"
STAGE_SORT = 90

# ---------------------------------------------------------------- 工作阶段策划（20 项）
WORK_STAGE_ITEMS = [
    ("whole_subjective_target", "整车主观性能目标定义"),
    ("whole_objective_target", "整车客观性能目标定义"),
    ("system_target", "系统目标定义"),
    ("component_target", "零部件目标定义"),
    ("n_sim", "N版仿真"),
    ("ab_sim", "A/B版仿真"),
    ("tire_virtual", "轮胎虚拟调校"),
    ("suspension_virtual", "悬架虚拟调校"),
    ("suspension_calib", "悬架标定"),
    ("steering_calib", "转向标定"),
    ("real_verify", "实车验证"),
    ("tire_tuning_eval", "轮胎调校评价"),
    ("suspension_tuning_eval", "悬架调校评价"),
    ("steering_tuning_eval", "转向调校评价"),
    ("kc_test", "K&C测试"),
    ("ride_test", "平顺性测试"),
    ("handling_test", "转向操稳测试"),
    ("damper_seal_eval", "减振封口件评价"),
    ("steering_limit_eval", "转向极限样件验证"),
    ("sop_consistency_eval", "量产一致性评价"),
]

CHECK_STATES = ["yes", "no", "same", "na"]  # 是 / 否 / 视同 / 不涉及

# ---------------------------------------------------------------- 进程管控表（6 个阶段 × 文档项）
PROCESS_CONTROL_STAGES = [
    ("n_ver", "N版", [
        ("vd_whole_target", "VD整车性能目标"),
        ("vd_design_report", "VD性能设计验证报告"),
        ("vd_feasibility", "VD性能可行性分析报告"),
        ("vd_system_component_target", "VD系统\\零部件性能目标"),
        ("dvpr_001", "VD性能设计验证计划 DVP&R-001"),
        ("qgg_self_eval", "QGG自评"),
    ]),
    ("ab_ver", "A/B版", [
        ("chassis_tuning_plan", "底盘调校匹配计划"),
        ("vd_design_report", "VD性能设计验证报告"),
        ("vd_feasibility", "VD性能可行性分析报告"),
        ("cloud_chariot_calib", "云辇软件虚拟标定报告"),
        ("steering_calib", "转向软件虚拟标定报告"),
        ("first_tuning_samples", "1st调校样件清单"),
        ("dvpr_002", "VD性能设计验证计划 DVP&R-002"),
        ("qgf_e_self_eval", "QGF/E自评"),
    ]),
    ("process_dev", "过程开发", [
        ("s0_component_list", "S0阶段零部件管控清单"),
        ("tuning_vehicle_check", "调校车状态点检表"),
        ("s0_verify_report", "S0阶段VD性能实车验证报告"),
        ("dvpr_003", "VD性能设计验证计划 DVP&R-003"),
        ("qgd_self_eval", "QGD自评-S1准入"),
    ]),
    ("s1", "S1", [
        ("s1_component_list", "S1阶段零部件管控清单"),
        ("s1_verify_report", "S1阶段VD性能实车验证报告"),
        ("tire_match_report", "轮胎调校匹配状态报告"),
        ("suspension_match_report", "悬架调校匹配状态报告"),
        ("steering_match_report", "转向调校匹配状态报告"),
        ("s1_design_report", "S1阶段设计验证报告"),
        ("d_release_report", "D状态发布报告"),
        ("dvpr_004", "VD性能设计验证计划 DVP&R-004"),
        ("qgc_self_eval", "QGC自评-S2准入"),
    ]),
    ("s2", "S2", [
        ("s2_component_list", "S2阶段VD零部件管控清单"),
        ("damper_seal_report", "减振器封口样件评价报告"),
        ("steering_limit_report", "转向系统极限公差样件评价报告"),
        ("dvpr_005", "VD性能设计验证计划 DVP&R-005"),
        ("qgb_self_eval", "QGB自评-S3准入"),
    ]),
    ("sop", "量产一致性确认", [
        ("p1_component_list", "P1阶段VD零部件管控清单"),
        ("qg_p1_self_eval", "QG-P1自评-小批量验证准入"),
        ("sop_consistency_report", "VD性能量产一致性验证报告"),
        ("vd_approval_report", "VD性能认可报告"),
        ("qga_self_eval", "QGA自评-SOP准入"),
    ]),
]

# ---------------------------------------------------------------- 项目节点（10 个日期节点）
MILESTONE_NODES = [
    ("style_plan", "造型及方案阶段"),
    ("a_data", "A版数据"),
    ("b_data", "B版数据"),
    ("process_dev", "过程开发"),
    ("s0_trial", "S0试制"),
    ("s1_trial", "S1试制"),
    ("s2_trial", "S2试制"),
    ("s3_trial", "S3试制"),
    ("p1", "P1"),
    ("sop", "SOP"),
]

PROJECT_CATEGORIES = ["I", "II", "III"]  # Ⅰ类 / Ⅱ类 / Ⅲ类

TUNING_DOMAINS = [
    ("damper", "减振器调校策划"),
    ("spring_stabilizer", "弹簧&稳定杆开发策划"),
    ("tire", "轮胎调校策划"),
    ("steering", "转向调校策划"),
]
TUNING_DOMAIN_LABELS = dict(TUNING_DOMAINS)

TUNING_RESULT_KINDS = {
    "new": "全新调校",
    "borrow": "借用",
    "same": "视同",
    "other": "其它",
}

DAMPER_TYPES = ["传统阀系", "云辇C", "云辇M", "云辇A", "云辇P", "云辇X", "云辇X+A", "云辇X+P"]

MARKET_POSITIONS = ["L", "A", "C", "U"]

PERF_IMPROVE_DIRECTIONS = [
    ("handling", "操控性能提升"),
    ("comfort", "舒适性能提升"),
    ("steering", "转向性能提升"),
]

# ---------------------------------------------------------------- 平台开发目录（三级）
# 顺序即左侧目录树顺序；page_key 是路由与视图配方的键，改名不影响数据。
PLATFORM_PAGES = [
    ("platform-basic", "基本信息"),
    ("platform-target", "平台目标"),
    ("platform-system-parts", "系统&零部件性能目标"),
    ("platform-sim-basic", "基础性能仿真设计"),
    ("platform-sim-ext", "拓展性能仿真设计"),
    ("platform-virtual-tuning", "虚拟调校"),
    ("platform-real-vehicle", "实车验证"),
    ("platform-docs", "体系文件"),
]
PLATFORM_PAGE_LABELS = dict(PLATFORM_PAGES)

# 仿真方案"自动生成"只在两页生效，这里给出稳定 key，避免各处写字符串
PAGE_SIM_BASIC_KEY = "platform-sim-basic"
PAGE_SIM_EXT_KEY = "platform-sim-ext"

# 平台晋阶节点（与项目节点分开：平台按平台节点晋阶）
PLATFORM_NODES = [
    ("platform_kickoff", "平台立项"),
    ("scheme_freeze", "平台方案冻结"),
    ("a_data", "A版数据"),
    ("b_data", "B版数据"),
    ("sop", "SOP"),
]

# 开发团队（平台级角色，值是人员名，不做权限，只做展示）
PLATFORM_TEAM_ROLES = [
    ("platform_director", "平台总监"),
    ("platform_rd_manager", "平台研发经理"),
    ("platform_vd_lead", "平台VD主管"),
    ("chassis_platform_lead", "底盘平台主管"),
    ("chassis_platform_manager", "底盘平台经理"),
]

# 指标治理两列（平台目标页每行都有）
# 受控等级取值需求文档列为待澄清项，先按 A/B/C 三档，可在这里改
CONTROL_LEVELS = ["A", "B", "C"]
METRIC_SCOPES = [
    ("platform_project", "平台+项目"),
    ("platform", "平台"),
    ("project", "项目"),
]
METRIC_SCOPE_LABELS = dict(METRIC_SCOPES)

# 体系文件（按最新版本导出/自动生成；source_page 为空表示由多个页面汇总生成）
DOC_ITEMS = [
    ("whole_target", "整车性能目标", "platform-target"),
    ("system_component_target", "系统&零部件性能目标", "platform-system-parts"),
    ("basic_design_report", "基础性能设计验证报告", "platform-sim-basic"),
    ("ext_design_report", "拓展性能设计验证报告", "platform-sim-ext"),
    ("virtual_tuning_report", "虚拟调校报告", "platform-virtual-tuning"),
    ("feasibility_report", "可行性分析报告", None),
    ("dvp", "DVP", None),
]

# 仿真设计页的仿真方案分组（由平台方案自动生成，方案内容本身存表单值）
SIM_BASIC_GROUPS = [
    ("kc", "K&C仿真方案"),
    ("modal", "模态仿真方案"),
]
SIM_EXT_GROUPS = [
    ("spring", "弹簧"),
    ("stabilizer", "稳定杆"),
    ("tire", "轮胎"),
    ("damper", "阻尼"),
    ("handling", "操控性能仿真"),
    ("comfort", "舒适性能仿真"),
]

# 衬套/悬置等零部件模块，平台目标与系统&零部件目标页共用
PARTS_MODULES = [
    ("spring", "弹簧"),
    ("stabilizer", "稳定杆"),
    ("damper", "减振器"),
    ("bumpStop", "缓冲体"),
    ("bushing", "衬套/悬置状态"),
    ("bushingStiffness", "衬套静刚度"),
    ("bushingParam", "衬套参数"),
    ("bushingHydraulic", "液压衬套"),
    ("ballJointTorque", "球头工作力矩"),
    ("subframeMountStiffness", "副车架接附点刚度"),
    ("unsprungMass", "簧下质量"),
    ("structuralStiffness", "零部件本体刚度"),
    ("hardpoint", "悬架硬点"),
    ("ptMountHardpoint", "动力总成硬点"),
]
