"""输出侧验证（Verify 层）— 在 LLM 输出落库前做确定性校验

对应《AI Agents 深入解析》1.2 节「验证」功能：自动判断模型操作结果的对错。
关键原则：验证只看结构化数据（解析后的 dict），不信任模型自由生成的文本，
因此这里的每一项校验都是确定性规则，不引入 LLM 二次判断。

校验项：
    1. 天数一致性（days 数量 == travel_days）
    2. 预算一致性（分项之和 == total，不一致则按分项重算 total 并标记修复）
    3. 每日三餐完整性（breakfast/lunch/dinner）
    4. 坐标范围（经纬度合法性）
    5. 关键字段非空
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ValidationReport:
    """一次输出验证的完整报告"""

    ok: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # 已自动修复的字段（用于审计：说明哪些值被系统纠正过）
    repaired: list[str] = field(default_factory=list)

    def add_error(self, msg: str) -> None:
        self.errors.append(msg)
        self.ok = False

    def add_warning(self, msg: str) -> None:
        self.warnings.append(msg)

    def add_repair(self, msg: str) -> None:
        self.repaired.append(msg)
        self.add_warning(f"已自动修复: {msg}")


MEAL_TYPES = ("breakfast", "lunch", "dinner")

# 空名字的兜底占位符（LLM 可能生成空 name，违反 schema 的 min_length=1）
_MEAL_NAME_FALLBACK = {
    "breakfast": "早餐",
    "lunch": "午餐",
    "dinner": "晚餐",
    "snack": "小吃",
}


def _repair_empty_name(obj: dict, key: str, fallback: str, report: ValidationReport, label: str) -> None:
    """修复空 name：若字段缺失或为空字符串，填入占位符并记录。"""
    name = obj.get(key)
    if not isinstance(name, str) or not name.strip():
        obj[key] = fallback
        report.add_repair(f"{label} name 为空，已填充 '{fallback}'")


def validate_plan(plan: dict, expected_days: int) -> ValidationReport:
    """校验 LLM 输出的旅行计划，并在可行时原地修复。

    Args:
        plan: 解析后的计划 dict（尚未构造 Pydantic 模型）
        expected_days: 请求的旅行天数

    Returns:
        ValidationReport —— 报告 ok / errors / warnings / repaired
    """
    report = ValidationReport()

    if not isinstance(plan, dict):
        report.add_error("计划不是有效的 JSON 对象")
        return report

    # ---- 1. 天数一致性 ----
    days = plan.get("days")
    if not isinstance(days, list) or not days:
        report.add_error("计划缺少 days 数组")
    elif expected_days > 0 and len(days) != expected_days:
        report.add_warning(
            f"days 数量({len(days)})与请求天数({expected_days})不一致"
        )

    # ---- 2. 每日三餐完整性 + 空 name 修复 ----
    for i, day in enumerate(days or []):
        if not isinstance(day, dict):
            report.add_error(f"第 {i + 1} 天不是有效对象")
            continue
        meals = day.get("meals") or []
        meal_types = {m.get("type") for m in meals if isinstance(m, dict)}
        missing = [t for t in MEAL_TYPES if t not in meal_types]
        if missing:
            report.add_warning(f"第 {i + 1} 天缺少餐饮: {', '.join(missing)}")

        # 修复景点空 name（对应 Attraction.name 的 min_length=1）
        for j, attr in enumerate(day.get("attractions", []) or []):
            if isinstance(attr, dict):
                _repair_empty_name(attr, "name", "未命名景点", report, f"第 {i + 1} 天第 {j + 1} 个景点")
                _check_location(report, attr.get("location"), f"第 {i + 1} 天景点 {attr.get('name', '?')}")

        # 修复餐饮空 name（对应 Meal.name 的 min_length=1）
        for j, meal in enumerate(meals):
            if isinstance(meal, dict):
                fallback = _MEAL_NAME_FALLBACK.get(meal.get("type"), "餐饮")
                _repair_empty_name(meal, "name", fallback, report, f"第 {i + 1} 天第 {j + 1} 餐")

        # 修复酒店空 name（对应 Hotel.name 的 min_length=1）
        hotel = day.get("hotel")
        if isinstance(hotel, dict):
            _repair_empty_name(hotel, "name", "未命名酒店", report, f"第 {i + 1} 天酒店")
            _check_location(report, hotel.get("location"), f"第 {i + 1} 天酒店")

    # ---- 4. 预算一致性 ----
    budget = plan.get("budget")
    if isinstance(budget, dict):
        components = [
            budget.get("total_attractions", 0),
            budget.get("total_hotels", 0),
            budget.get("total_meals", 0),
            budget.get("total_transportation", 0),
        ]
        try:
            components = [int(c) for c in components]
        except (TypeError, ValueError):
            report.add_error("预算分项包含非数字")
            components = []

        if components:
            declared_total = budget.get("total")
            computed_total = sum(components)
            if declared_total is None or int(declared_total) != computed_total:
                report.add_repair(
                    f"预算 total 由 {declared_total} 修正为分项之和 {computed_total}"
                )
                budget["total"] = computed_total

    # ---- 5. 关键字段非空 ----
    if not plan.get("city"):
        report.add_error("计划缺少 city 字段")

    return report


def _check_location(report: ValidationReport, location: Any, label: str) -> None:
    """校验经纬度范围（经度 -180..180，纬度 -90..90）。"""
    if not location:
        return

    if not isinstance(location, dict):
        report.add_warning(f"{label} 坐标格式非法")
        return

    lng = location.get("longitude")
    lat = location.get("latitude")

    try:
        lng_f = float(lng)
        lat_f = float(lat)
    except (TypeError, ValueError):
        report.add_warning(f"{label} 坐标非数字")
        return

    if not (-180.0 <= lng_f <= 180.0):
        report.add_warning(f"{label} 经度越界: {lng}")
    if not (-90.0 <= lat_f <= 90.0):
        report.add_warning(f"{label} 纬度越界: {lat}")
