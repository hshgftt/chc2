"""指标字典种子数据。

主观一级 3 项、主观二级 16 项、平顺性 20 项、操稳 22 项、转向 20 项。
真实项目的指标清单会由体系文件维护，这里给到"能跑起来 + 结构正确"的规模；
补指标只加数据，不改表。
"""

from __future__ import annotations

from app import constants as C

METRICS: list[dict] = []
_sort = {"value": 0}


def add(
    panel_code: str,
    group_name: str | None,
    code: str,
    name_zh: str,
    unit: str | None = None,
    direction: str = "max",
    default_form: str = "plain",
    name_en: str | None = None,
) -> None:
    _sort["value"] += 10
    METRICS.append(
        {
            "panel_code": panel_code,
            "group_name": group_name,
            "code": code,
            "name_zh": name_zh,
            "name_en": name_en,
            "unit": unit,
            "direction": direction,
            "default_form": default_form,
            "sort_no": _sort["value"],
        }
    )


# ---------------------------------------------------------------- 主观一级
add(C.PANEL_SUBJ_L1, "一级目标", "subj_l1_comfort", "舒适性能", "分")
add(C.PANEL_SUBJ_L1, "一级目标", "subj_l1_handling", "操控性能", "分")
add(C.PANEL_SUBJ_L1, "一级目标", "subj_l1_steering", "转向性能", "分")

# ---------------------------------------------------------------- 主观二级
for code, name, typ in [
    ("subj_l2_body_vertical", "车体垂向运动", "comfort"),
    ("subj_l2_vibration_comfort", "振动舒适性", "comfort"),
    ("subj_l2_impact_comfort", "冲击舒适性", "comfort"),
    ("subj_l2_maneuverability", "机动性", "handling"),
    ("subj_l2_straight_stability", "直线稳定性", "handling"),
    ("subj_l2_heave_control", "起伏控制", "handling"),
    ("subj_l2_accel_pitch", "加速俯仰", "handling"),
    ("subj_l2_brake_pitch", "制动俯仰", "handling"),
    ("subj_l2_roll_control", "侧倾控制", "handling"),
    ("subj_l2_steering_response", "转向响应", "handling"),
    ("subj_l2_limit_stability", "极限稳定性", "handling"),
    ("subj_l2_uss_os", "不足/过度转向特性", "handling"),
    ("subj_l2_steering_force", "转向力", "steering"),
    ("subj_l2_steering_return", "回正", "steering"),
    ("subj_l2_steering_feel", "质感", "steering"),
    ("subj_l2_steering_end_stop", "末端保护", "steering"),
]:
    add(C.PANEL_SUBJ_L2, "二级目标", code, name, "分")

# ---------------------------------------------------------------- 平顺性客观
for code, name in [
    ("ride_impact_driver_rail_x_30", "主驾导轨 X 向最大加速度@30km/h"),
    ("ride_impact_rear_rail_x_30", "后排导轨 X 向最大加速度@30km/h"),
    ("ride_impact_driver_rail_z_30", "主驾导轨 Z 向最大加速度@30km/h"),
    ("ride_impact_rear_rail_z_30", "后排导轨 Z 向最大加速度@30km/h"),
    ("ride_impact_driver_cushion_z_30", "主驾坐垫 Z 向最大加速度@30km/h"),
    ("ride_impact_rear_cushion_z_30", "后排坐垫 Z 向最大加速度@30km/h"),
    ("ride_impact_driver_rail_vdv_z_30", "主驾导轨 Z 向振动剂量值@30km/h"),
    ("ride_impact_rear_rail_vdv_z_30", "后排导轨 Z 向振动剂量值@30km/h"),
]:
    add(C.PANEL_RIDE, "冲击舒适性", code, name, "m/s²")

for road, label in [("cement", "水泥路"), ("asphalt", "沥青路")]:
    for pos, pos_label in [
        ("driver_seat", "主驾座椅"),
        ("rear_seat", "后排座椅"),
        ("driver_rail", "主驾导轨"),
        ("rear_rail", "后排导轨"),
        ("driver_cushion", "主驾坐垫"),
        ("rear_cushion", "后排坐垫"),
    ]:
        add(
            C.PANEL_RIDE,
            f"{label}振动舒适性",
            f"ride_{road}_{pos}_rms_60",
            f"{pos_label}综合总加权加速度 RMS@{label}60km/h",
            "m/s²",
        )

# ---------------------------------------------------------------- 操稳客观
add(C.PANEL_HANDLING, "机动性能", "handling_min_turning_diameter", "外前轮最小转弯直径", "m", "min")
add(C.PANEL_HANDLING, "侧倾控制", "handling_roll_gradient_0_3g", "0.3g 侧倾梯度", "°/g", "min")
add(C.PANEL_HANDLING, "侧倾控制", "handling_roll_velocity_step_0_3g_80", "0.3g 角阶跃侧倾角速度@80km/h", "°/s", "min")
add(C.PANEL_HANDLING, "侧倾控制", "handling_roll_oscillation_impulse_120", "0.3g 角脉冲晃动次数@120km/h", "次", "min")
add(C.PANEL_HANDLING, "加速俯仰", "handling_accel_pitch_gradient", "加速稳态俯仰梯度", "°/g", "min")
add(C.PANEL_HANDLING, "加速俯仰", "handling_max_accel_pitch_angle", "最大加速俯仰角", "°", "min")
add(C.PANEL_HANDLING, "加速俯仰", "handling_max_accel_pitch_rate", "最大加速俯仰角速度", "°/s", "min")
add(C.PANEL_HANDLING, "制动俯仰", "handling_brake_pitch_gradient", "制动稳态俯仰梯度", "°/g", "min")
add(C.PANEL_HANDLING, "制动俯仰", "handling_brake_jerk_5", "全力制动窜动次数@5km/h", "次", "min")
add(C.PANEL_HANDLING, "制动俯仰", "handling_brake_max_dive_5", "全力制动最大俯角@5km/h", "°", "min")
add(C.PANEL_HANDLING, "制动俯仰", "handling_brake_pitch_count_5", "全力制动俯仰次数@5km/h", "次", "min")
add(C.PANEL_HANDLING, "制动俯仰", "handling_brake_max_dive_0_3g_3", "0.3g 制动最大俯角@3km/h", "°", "min")
add(C.PANEL_HANDLING, "垂向控制", "handling_front_vertical_peak_100", "前轴垂向位移最大峰值@100km/h高环起伏路", "mm", "min")
add(C.PANEL_HANDLING, "垂向控制", "handling_rear_vertical_peak_100", "后轴垂向位移最大峰值@100km/h高环起伏路", "mm", "min")
add(C.PANEL_HANDLING, "垂向控制", "handling_pitch_rate_peak_100", "俯仰角速度最大峰值@100km/h高环起伏路", "°/s", "min")
add(
    C.PANEL_HANDLING,
    "转向响应",
    "handling_linear_steering_sensitivity",
    "线性区转向灵敏度",
    "g/100°",
    "range",
    "range_closed",
)
add(C.PANEL_HANDLING, "转向响应", "handling_lat_accel_response_time_0_3g_80", "0.3g 角阶跃侧向加速度响应时间@80km/h", "s", "min")
add(C.PANEL_HANDLING, "极限稳定性", "handling_yaw_rate_overshoot_0_3g_80", "0.3g 角阶跃横摆角速度超调量@80km/h", "%", "min")
for g in ("0_3", "0_5", "0_7"):
    add(
        C.PANEL_HANDLING,
        "极限稳定性",
        f"handling_uss_{g}g",
        f"{g.replace('_', '.')}g 不足转向度",
        "°/g",
        "max",
        "formula_gte",
    )
add(C.PANEL_HANDLING, "极限稳定性", "handling_moose_test_speed", "麋鹿通过速度", "km/h")

# ---------------------------------------------------------------- 转向客观
for code, name, unit, direction in [
    ("steering_force_avg_90_10dps", "±90°平均转向力@原地10°/s", "N·m", "min"),
    ("steering_force_90pct_max_400", "90%最大转向力@原地400°/s", "N·m", "min"),
    ("steering_force_avg_180_10kph", "180°平均转向力@10km/h 90°/s", "N·m", "min"),
    ("steering_force_0_1g_40", "0.1g 处转向力@40km/h", "N·m", "min"),
    ("steering_force_max_slope_40", "最大斜率@40km/h", "N·m", "min"),
    ("steering_force_gentle_slope_40", "平缓斜率@40km/h", "N·m", "min"),
    ("steering_force_0_1g_100", "0.1g 处转向力@100km/h", "N·m", "min"),
    ("steering_force_max_slope_100", "最大斜率@100km/h", "N·m", "min"),
    ("steering_force_gentle_slope_100", "平缓斜率@100km/h", "N·m", "min"),
    ("steering_hysteresis_torque_100", "转向力矩转角迟滞@100km/h", "N·m", "min"),
    ("steering_hysteresis_response_100", "转向响应转角迟滞@100km/h", "°", "min"),
    ("steering_return_time_10", "全行程回正时间@10km/h", "s", "min"),
    ("steering_return_speed_10", "全行程回正最大转速@10km/h", "°/s", "max"),
    ("steering_residual_angle_low", "转向盘残留角（低速回正）", "°", "min"),
    ("steering_residual_angle_high", "转向盘残留角（高速回正）", "°", "min"),
    ("steering_force_90pct_max_650", "90%最大转向力@原地650°/s", "N·m", "min"),
    ("steering_wheel_angle_pp_bump_20", "转向盘转角峰峰值（单轮20km/h过减速带）", "°", "min"),
    ("steering_torque_ripple_10dps", "力矩波动@原地10°/s", "N·m", "min"),
    ("steering_center_ripple", "中心区换向力矩波动@原地", "N·m", "min"),
    ("steering_limit_ripple", "极限位置换向力矩波动@原地", "N·m", "min"),
]:
    add(C.PANEL_STEERING, "转向性能", code, name, unit, direction)


CATALOG_VERSION = "1.0"