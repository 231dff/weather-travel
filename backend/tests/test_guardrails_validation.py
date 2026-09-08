"""护栏与验证层单元测试（无外部框架依赖）"""

from app.core.guardrails import (
    sanitize_free_text,
    redact_pii,
    redact_pii_in_plan,
    has_pii,
)
from app.core.validation import validate_plan


class TestInputGuardrails:
    def test_sanitize_removes_control_chars(self):
        raw = "hello\x00world\x1f"
        cleaned = sanitize_free_text(raw)
        assert "\x00" not in cleaned
        assert "\x1f" not in cleaned

    def test_sanitize_truncates(self):
        assert len(sanitize_free_text("x" * 5000, max_length=100)) == 100

    def test_sanitize_empty(self):
        assert sanitize_free_text("") == ""
        assert sanitize_free_text(None) == ""


class TestOutputPII:
    def test_redact_phone(self):
        out = redact_pii("请联系 13812345678 确认")
        assert "13812345678" not in out
        assert "138****5678" in out

    def test_redact_id_card(self):
        out = redact_pii("证件号 110101199003071234")
        assert "110101199003071234" not in out
        assert "110101********1234" in out

    def test_has_pii_detects(self):
        assert has_pii("手机 13812345678") is True
        assert has_pii("没有敏感信息") is False

    def test_redact_pii_in_plan(self):
        plan = {
            "overall_suggestions": "联系 13812345678",
            "days": [{"description": "证件 110101199003071234"}],
        }
        out = redact_pii_in_plan(plan)
        assert "13812345678" not in out["overall_suggestions"]
        assert "110101199003071234" not in out["days"][0]["description"]


class TestOutputValidation:
    def _valid_plan(self, days=1):
        return {
            "city": "北京",
            "start_date": "2025-06-01",
            "end_date": "2025-06-01",
            "days": [
                {
                    "date": "2025-06-01",
                    "day_index": 0,
                    "description": "测试",
                    "attractions": [
                        {"name": "故宫", "location": {"longitude": 116.39, "latitude": 39.91}}
                    ],
                    "hotel": {"name": "酒店", "location": {"longitude": 116.39, "latitude": 39.91}},
                    "meals": [
                        {"type": "breakfast"}, {"type": "lunch"}, {"type": "dinner"}
                    ],
                }
            ],
            "budget": {
                "total_attractions": 60,
                "total_hotels": 300,
                "total_meals": 120,
                "total_transportation": 50,
                "total": 530,
            },
        }

    def test_valid_plan_passes(self):
        report = validate_plan(self._valid_plan(), expected_days=1)
        assert report.ok is True
        assert report.errors == []

    def test_budget_mismatch_repaired(self):
        plan = self._valid_plan()
        plan["budget"]["total"] = 999  # 错误 total
        report = validate_plan(plan, expected_days=1)
        assert report.ok is True  # 可修复，不算错误
        assert plan["budget"]["total"] == 530  # 已修复
        assert report.repaired

    def test_missing_meal_warns(self):
        plan = self._valid_plan()
        plan["days"][0]["meals"] = [{"type": "breakfast"}]
        report = validate_plan(plan, expected_days=1)
        assert any("lunch" in w for w in report.warnings)

    def test_day_count_mismatch_warns(self):
        plan = self._valid_plan(days=1)
        report = validate_plan(plan, expected_days=3)
        assert any("天数" in w or "不一致" in w for w in report.warnings)

    def test_missing_days_is_error(self):
        report = validate_plan({"city": "北京"}, expected_days=1)
        assert report.ok is False

    def test_out_of_range_coords_warn(self):
        plan = self._valid_plan()
        plan["days"][0]["attractions"][0]["location"] = {"longitude": 999, "latitude": 39.91}
        report = validate_plan(plan, expected_days=1)
        assert any("经度" in w for w in report.warnings)
