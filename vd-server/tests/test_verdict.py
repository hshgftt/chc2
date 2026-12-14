from decimal import Decimal

import pytest

from app.services.verdict import (
    Value,
    bds_metrics,
    competitiveness,
    lacu,
    representative,
)

V = Value


def test_representative_uses_upper_bound_for_min_direction():
    assert representative(V("lte", None, Decimal("11.6")), "min") == Decimal("11.6")
    assert representative(V("plain", Decimal("5"), Decimal("5")), "max") == Decimal("5")
    assert representative(None, "max") is None


def test_competitiveness_min_direction():
    project = [V("lte", None, Decimal("11.6"))]
    core = [V("plain", Decimal("11.2"), Decimal("11.2"))]
    assert competitiveness(project, core, "min") == "NON_COMPETITIVE"

    project = [V("lte", None, Decimal("11.0"))]
    assert competitiveness(project, core, "min") == "COMPETITIVE"


def test_competitiveness_tie_counts_as_competitive():
    project = [V("lte", None, Decimal("3.2"))]
    core = [V("plain", Decimal("3.2"), Decimal("3.2"))]
    assert competitiveness(project, core, "min") == "COMPETITIVE"


def test_competitiveness_missing_side_returns_none():
    assert competitiveness([V("plain", Decimal("1"), Decimal("1"))], [], "max") is None


def test_competitiveness_multi_mode_takes_best_each_side():
    # 本项目两个模式：6.0 与 7.0；核心竞品两台：6.5 与 5.0 → 本项目最优 7.0 >= 核心最优 6.5
    project = [V("plain", Decimal("6"), Decimal("6")), V("plain", Decimal("7"), Decimal("7"))]
    core = [V("plain", Decimal("6.5"), Decimal("6.5")), V("plain", Decimal("5"), Decimal("5"))]
    assert competitiveness(project, core, "max") == "COMPETITIVE"


def test_lacu_bands():
    assert lacu([V("plain", Decimal("8"), Decimal("8"))], [V("plain", Decimal("7.5"), Decimal("7.5"))]) == "L"
    assert lacu([V("plain", Decimal("7.75"), Decimal("7.75"))], [V("plain", Decimal("7.5"), Decimal("7.5"))]) == "A"
    assert lacu([V("plain", Decimal("7.5"), Decimal("7.5"))], [V("plain", Decimal("7.5"), Decimal("7.5"))]) == "C"
    assert lacu([V("plain", Decimal("7"), Decimal("7"))], [V("plain", Decimal("7.5"), Decimal("7.5"))]) == "U"


def test_lacu_float_tolerance():
    # 7.8 - 7.3 在浮点里是 0.4999999...，必须靠容差判成 L
    assert lacu([V("plain", Decimal("7.8"), Decimal("7.8"))], [V("plain", Decimal("7.3"), Decimal("7.3"))]) == "L"


def test_bds_metrics_floor_kicks_in():
    out = bds_metrics(520, "运动")
    assert "handling_uss_0_3g" in out
    value = out["handling_uss_0_3g"]
    # 0.0063*520 - 1.51 = 1.766, ±0.3 → 下限 1.466 < 1.6，触发下限
    assert value["value_form"] == "formula_gte"
    assert value["num_min"] == 1.6
    assert out["handling_linear_steering_sensitivity"]["num_max"] == pytest.approx(2.25 - 0.0017 * 520 + 0.1)


def test_bds_metrics_without_style_skips_linear_sensitivity():
    out = bds_metrics(520, None)
    assert "handling_linear_steering_sensitivity" not in out
    assert "handling_uss_0_3g" in out


def test_bds_metrics_without_cg_returns_empty():
    assert bds_metrics(None, "运动") == {}