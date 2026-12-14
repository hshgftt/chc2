"""模块契约表（与《平台表格结构接口说明 v2.0》第五节对齐）。

只做三件事：模块中文名、拼 row_key 用的结构字段、行显示名取哪个字段。
真正的字段清单不在这里硬编码 —— 它来自接口的 moduleCatalog 或实际行数据。
"""

from __future__ import annotations

MODULE_LABELS: dict[str, str] = {
    "suspension": "悬架基本信息",
    "powertrain": "动力总成基本信息",
    "damper": "减振器基本信息",
    "body": "车身指标",
    "bodyMount": "车身安装点",
    "seat": "座椅指标",
    "kc": "悬架K&C特性",
    "rigidModal": "刚体模态",
    "wheelAlignment": "初始四轮定位",
    "suspensionTravel": "悬架行程",
    "unsprungMass": "簧下质量",
    "structureImage": "结构示意图",
    "hardpoint": "基础硬点",
    "hardpointEvolution": "硬点演变",
    "bushing": "衬套目标",
    "bushingStiffness": "衬套刚度",
    "bushingParam": "衬套参数",
    "bushingHydraulic": "液压衬套",
    "ballJointTorque": "球头工作力矩",
    "structuralStiffness": "结构件刚度",
    "subframeMountStiffness": "副车架安装点刚度",
    "ptMountHardpoint": "悬置硬点",
    "ptMountInfo": "悬置目标",
    "ptMountStiffness": "悬置刚度",
    "ptMountParam": "悬置参数",
    "ptMountHydraulic": "液压悬置",
    "spring": "拓展性能-弹簧",
    "stabilizer": "拓展性能-稳定杆",
    "bumpStop": "拓展性能-缓冲体",
    "damperCell": "拓展性能-阻尼数据",
    "damperRow": "拓展性能-阻尼行定义",
    "tire": "拓展性能-轮胎",
    "steeringColumn": "前转向助力形式",
    "steeringTarget": "前转向目标",
    "rearSteeringTarget": "后转向目标",
}

# 拼 row_key 的结构字段（顺序固定，接口文档第六节）
MODULE_ROW_FIELDS: dict[str, list[str]] = {
    "suspension": ["category", "suspensionType", "suspensionScheme", "trackWidth"],
    "powertrain": ["category", "ptName", "ptType", "mountType"],
    "damper": ["damperType"],
    "body": ["indexName"],
    "bodyMount": ["section", "mountType", "indexName"],
    "seat": ["section", "indexName"],
    "kc": ["section", "condition", "indexName"],
    "rigidModal": ["category", "indexName", "direction"],
    "wheelAlignment": ["loadType", "indexName"],
    "suspensionTravel": ["indexName"],
    "unsprungMass": ["indexName"],
    "structureImage": ["category", "scheme", "imageType", "name"],
    "hardpoint": ["category", "suspensionScheme", "code", "name"],
    "hardpointEvolution": ["category", "suspensionScheme", "scheme", "trackWidth", "hardpoint"],
    "bushing": ["category", "suspensionScheme", "code", "name"],
    "bushingStiffness": ["bushingCode", "bushingName", "label", "directionNote"],
    "bushingParam": ["bushingCode", "bushingName", "paramType", "indexName"],
    "bushingHydraulic": ["bushingCode", "bushingName", "amplitude", "frequency", "frequency2"],
    "ballJointTorque": ["category", "scheme", "part"],
    "structuralStiffness": ["category", "scheme", "structureName", "direction"],
    "subframeMountStiffness": ["category", "suspensionScheme", "mountType", "indexName"],
    "ptMountHardpoint": ["category", "ptName", "code", "name"],
    "ptMountInfo": ["category", "ptName", "code", "name"],
    "ptMountStiffness": ["ptName", "mountName", "label", "directionNote"],
    "ptMountParam": ["ptName", "mountName", "paramType", "indexName"],
    "ptMountHydraulic": ["ptName", "mountName", "amplitude", "frequency", "frequency2"],
    "spring": ["springType", "metric"],
    "stabilizer": ["optionType", "metric"],
    "bumpStop": ["block", "gradientName", "metric"],
    "damperCell": ["damperType", "block", "rowKey", "columnKey"],
    "damperRow": ["damperType", "block", "rowKey"],
    "tire": ["position", "name"],
    "steeringColumn": ["columnName"],
    "steeringTarget": ["rowIndex"],
    "rearSteeringTarget": ["sortOrder"],
}

# 行名需要多个字段拼起来的模块（顺序即拼接顺序）
MODULE_COMPOSITE_NAME: dict[str, list[str]] = {
    "bushingStiffness": ["bushingName", "label"],
    "ptMountStiffness": ["mountName", "label"],
    "bushingParam": ["bushingName", "paramType", "indexName"],
    "ptMountParam": ["mountName", "paramType", "indexName"],
    "spring": ["springType", "metric"],
    "stabilizer": ["optionType", "metric"],
    "tire": ["position", "name"],
}

# 行显示名的取值优先级
MODULE_NAME_FIELDS: dict[str, list[str]] = {
    "bushing": ["name", "bushingName", "code"],
    "bushingStiffness": ["bushingName", "directionNote", "label"],
    "bushingParam": ["indexName", "paramType"],
    "hardpoint": ["name", "code"],
    "subframeMountStiffness": ["indexName", "mountType"],
    "ptMountInfo": ["name", "code"],
    "ptMountStiffness": ["mountName", "directionNote"],
    "tire": ["name", "position"],
    "body": ["indexName"],
    "seat": ["indexName"],
    "bodyMount": ["indexName", "mountType"],
    "kc": ["indexName", "condition"],
    "rigidModal": ["indexName", "direction"],
    "wheelAlignment": ["indexName"],
    "spring": ["metric", "springType"],
    "stabilizer": ["metric", "optionType"],
    "bumpStop": ["gradientName", "metric", "block"],
    "structuralStiffness": ["structureName", "direction"],
    "ballJointTorque": ["part"],
    "damper": ["damperType"],
    "damperRow": ["rowKey"],
    "damperCell": ["rowKey", "columnKey"],
    "suspension": ["suspensionScheme", "suspensionType"],
    "powertrain": ["ptName", "ptType"],
    "structureImage": ["name", "imageType"],
    "hardpointEvolution": ["hardpoint"],
}

# 结构字段里不需要当"数据列"的键（它们是行身份或元信息，不是可填值）
ROW_IDENTITY_FIELDS: dict[str, set[str]] = {
    key: set(fields) for key, fields in MODULE_ROW_FIELDS.items()
}
ROW_IDENTITY_FIELDS["bushing"] |= {"supplier", "hydraulic", "bearing", "linearLength", "comfort", "designLimit", "legendCount"}
ROW_IDENTITY_FIELDS["bushingStiffness"] |= {"directionNote"}
ROW_IDENTITY_FIELDS["bushingParam"] |= {"englishName", "englishAbbr", "unit"}
ROW_IDENTITY_FIELDS["hardpoint"] |= {"nameEn", "abbr"}
ROW_IDENTITY_FIELDS["kc"] |= {"englishName", "englishAbbr", "unit", "isDefaultCondition"}
ROW_IDENTITY_FIELDS["seat"] |= {"englishName", "englishAbbr", "unit"}
ROW_IDENTITY_FIELDS["body"] |= {"englishName", "englishAbbr", "unit", "isFixed"}
ROW_IDENTITY_FIELDS["ptMountInfo"] |= {"hydraulic", "bearing", "linearLength", "designLimit", "legendCount"}


# 接口没给 moduleCatalog 时的字段中文名兜底：key → 人话
FIELD_LABELS: dict[str, str] = {
    "value": "目标值",
    "unit": "单位",
    "damperNote": "备注",
    "springType": "弹簧",
    "metric": "指标",
    "position": "位置",
    "name": "名称",
    "spec": "规格",
    "hydraulic": "液压",
    "bearing": "轴承",
    "comfort": "舒适",
    "designLimit": "设计限位",
    "linearLength": "线性段长度",
    "legendCount": "图例数",
    "category": "分类",
    "suspensionScheme": "悬架方案",
    "code": "编号",
    "supplier": "供应商",
    "indexName": "指标",
    "mountType": "安装型式",
    "direction": "方向",
    "loadType": "工况",
    "condition": "工况",
    "directionNote": "方向说明",
    "part": "部件",
    "scheme": "方案",
    "structureName": "结构件",
    "trackWidth": "轮距",
    "block": "段",
    "gradientName": "梯度",
}

# 只是元信息、不该成为可填列的键
META_ONLY_FIELDS = {"unit"}


def field_label(key: str) -> str:
    return FIELD_LABELS.get(key, key)


def row_name(module_key: str, attrs: dict, row_key: str) -> str:
    # 一行由「对象 + 子项」共同定义时，名字要拼起来，否则同对象的多行看不出区别
    composite = MODULE_COMPOSITE_NAME.get(module_key)
    if composite:
        parts = [str(attrs.get(f)) for f in composite if attrs.get(f)]
        if parts:
            return " · ".join(parts)
    for field in MODULE_NAME_FIELDS.get(module_key, []):
        value = attrs.get(field)
        if value:
            return str(value)
    return row_key


def derive_field_keys(module_key: str, attrs: dict) -> list[tuple[str, str, str | None]]:
    """从一行数据反推可填字段：(field_key, 中文名, 单位)。

    接口没给 moduleCatalog 时用这个兜底；跳过的键是行身份字段，
    `unit` 这类元信息不当可填列，只借来当 value 列的单位。
    """
    skip = ROW_IDENTITY_FIELDS.get(module_key, set())
    unit = attrs.get("unit") if isinstance(attrs.get("unit"), str) else None
    result: list[tuple[str, str, str | None]] = []
    for key, value in attrs.items():
        if key in skip or key in META_ONLY_FIELDS:
            continue
        if not isinstance(value, (int, float, str)) or isinstance(value, bool):
            continue
        result.append((key, field_label(key), unit if key == "value" else None))
    return result