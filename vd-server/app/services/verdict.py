"""判定与派生计算（纯函数，不碰数据库）。

三条规则从原系统迁过来，但不再依赖字符串解析：
- 目标竞争力：本项目最优 vs 核心竞品最优，持平算有竞争力；
- LACU：主观分差值 0.5 / 0.25 / 0 分档；
- BDS 衍生指标：由质心高 + 驾驶风格现场算，覆盖 BDS 原始值。

原实现用正则去剥 "≤" / "≥" / 区间 / 公式串，这里直接用 num_min / num_max，
同一个函数同时服务展示期与落库期，口径只有一个。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

EPS = Decimal("1e-9")

VERDICT_COMPETITIVE = "COMPETITIVE"
VERDICT_NON_COMPETITIVE = "NON_COMPETITIVE"


@dataclass(frozen=True)
class Value:
    """一个单元格的可比较形态。num_min/num_max 至少有一个。"""

    form: str
    num_min: Decimal | None
    num_max: Decimal | None
    text: str | None = None


def representative(value: Value | None, direction: str) -> Decimal | None:
    """取"代表值"参与比较。

    direction=min（越小越好，如转弯直径）：比上限，即 num_max；
    direction=max（越大越好，如侧倾梯度下限）：比下限，即 num_min；
    range：按下限比，与 max 同口径。
    """
    if value is None:
        return None
    if direction == "min":
        return value.num_max if value.num_max is not None else value.num_min
    return value.num_min if value.num_min is not None else value.num_max


def competitiveness(
    project_values: list[Value],
    core_values: list[Value],
    direction: str,
) -> str | None:
    """本项目最优 vs 核心竞品最优。任一侧缺值返回 None（单元格留空）。"""
    project_reps = [r for r in (representative(v, direction) for v in project_values) if r is not None]
    core_reps = [r for r in (representative(v, direction) for v in core_values) if r is not None]
    if not project_reps or not core_reps:
        return None

    if direction == "min":
        best_p, best_c = min(project_reps), min(core_reps)
        return VERDICT_COMPETITIVE if best_p <= best_c + EPS else VERDICT_NON_COMPETITIVE

    best_p, best_c = max(project_reps), max(core_reps)
    return VERDICT_COMPETITIVE if best_p >= best_c - EPS else VERDICT_NON_COMPETITIVE


def lacu(project_scores: list[Value], core_scores: list[Value]) -> str | None:
    """主观评分差值分档：>=0.5 L，>=0.25 A，>=0 C，其余 U。"""
    p = [r for r in (representative(v, "max") for v in project_scores) if r is not None]
    c = [r for r in (representative(v, "max") for v in core_scores) if r is not None]
    if not p or not c:
        return None
    diff = max(p) - max(c)
    if diff >= Decimal("0.5") - EPS:
        return "L"
    if diff >= Decimal("0.25") - EPS:
        return "A"
    if diff >= -EPS:
        return "C"
    return "U"


# ------------------------------------------------------------------ BDS 衍生指标
@dataclass(frozen=True)
class BdsRule:
    code: str
    k: Decimal | None = None
    b: Decimal | None = None
    base_sport: Decimal | None = None
    base_comfort: Decimal | None = None
    tol: Decimal = Decimal("0")
    floor: Decimal | None = None


BDS_RULES: tuple[BdsRule, ...] = (
    BdsRule(
        code="handling_linear_steering_sensitivity",
        k=Decimal("-0.0017"),
        base_sport=Decimal("2.25"),
        base_comfort=Decimal("2.15"),
        tol=Decimal("0.1"),
    ),
    BdsRule(code="handling_uss_0_3g", k=Decimal("0.0063"), b=Decimal("-1.51"), tol=Decimal("0.3"), floor=Decimal("1.6")),
    BdsRule(code="handling_uss_0_5g", k=Decimal("0.0158"), b=Decimal("-5.7181"), tol=Decimal("0.6"), floor=Decimal("1.92")),
    BdsRule(code="handling_uss_0_7g", k=Decimal("0.0313"), b=Decimal("-12.454"), tol=Decimal("1.0"), floor=Decimal("2.4")),
)


def _style_kind(driving_style: str | None) -> str | None:
    if not driving_style:
        return None
    if "运动" in driving_style:
        return "sport"
    if "舒适" in driving_style:
        return "comfort"
    return None


def _fmt(value: Decimal) -> str:
    normalized = value.normalize()
    return format(normalized, "f")


def bds_metrics(cg_height_mm: Decimal | float | None, driving_style: str | None) -> dict[str, dict]:
    """质心高 + 驾驶风格 → 4 个操控衍生指标。质心高无效时全部返回空。"""
    if cg_height_mm is None:
        return {}
    cg = Decimal(str(cg_height_mm))
    style = _style_kind(driving_style)

    result: dict[str, dict] = {}
    for rule in BDS_RULES:
        if rule.base_sport is not None:
            if style is None:
                continue  # 线性区转向灵敏度离开驾驶风格无法计算
            center = rule.k * cg + (rule.base_sport if style == "sport" else rule.base_comfort)
        else:
            center = rule.k * cg + rule.b

        low = center - rule.tol
        high = center + rule.tol
        form = "range_closed"
        text = f"[{_fmt(low)}, {_fmt(high)}]"
        if rule.floor is not None and low < rule.floor:
            low = rule.floor
            form = "formula_gte"
            text = f"y=({_fmt(rule.k)}x{'+' if rule.b >= 0 else '-'}{_fmt(abs(rule.b))})±{_fmt(rule.tol)}, y>={_fmt(rule.floor)}"
        result[rule.code] = {
            "value_form": form,
            "num_min": float(low),
            "num_max": float(high),
            "text_value": text,
        }
    return result