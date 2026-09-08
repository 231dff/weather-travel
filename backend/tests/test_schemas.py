"""Schema validation tests"""

import pytest
from pydantic import ValidationError
from app.models.schemas import (
    TripRequest,
    Location,
    WeatherInfo,
    DayPlan,
    TripPlan,
    Budget,
)


class TestTripRequest:
    """旅行请求校验"""

    def valid_request(self, **overrides):
        defaults = {
            "city": "北京",
            "start_date": "2025-06-01",
            "end_date": "2025-06-03",
            "travel_days": 3,
            "transportation": "公共交通",
            "accommodation": "经济型酒店",
            "preferences": ["历史文化"],
        }
        return {**defaults, **overrides}

    def test_valid_request(self):
        r = TripRequest(**self.valid_request())
        assert r.city == "北京"
        assert r.travel_days == 3

    def test_invalid_date_format(self):
        with pytest.raises(ValidationError):
            TripRequest(**self.valid_request(start_date="06-01-2025"))

    def test_end_before_start(self):
        with pytest.raises(ValidationError):
            TripRequest(
                **self.valid_request(
                    start_date="2025-06-05",
                    end_date="2025-06-01",
                    travel_days=1,
                )
            )

    def test_days_mismatch(self):
        """日期范围 6/1~6/3 应是 3 天"""
        with pytest.raises(ValidationError):
            TripRequest(**self.valid_request(travel_days=5))

    def test_days_zero(self):
        with pytest.raises(ValidationError):
            TripRequest(**self.valid_request(travel_days=0))

    def test_days_max_30(self):
        """max 30 天"""
        with pytest.raises(ValidationError):
            TripRequest(**self.valid_request(travel_days=31))

    def test_city_too_long(self):
        with pytest.raises(ValidationError):
            TripRequest(**self.valid_request(city="A" * 51))

    def test_empty_preferences_ok(self):
        r = TripRequest(**self.valid_request(preferences=[]))
        assert r.preferences == []

    def test_free_text_max(self):
        with pytest.raises(ValidationError):
            TripRequest(**self.valid_request(free_text_input="x" * 2001))


class TestWeatherInfo:
    """天气信息温度解析"""

    def test_clean_int_temp(self):
        w = WeatherInfo(date="2025-06-01", day_temp=25, night_temp=15)
        assert w.day_temp == 25
        assert w.night_temp == 15

    def test_temp_with_unit(self):
        w = WeatherInfo(
            date="2025-06-01", day_temp="25°C", night_temp="15℃"
        )
        assert w.day_temp == 25
        assert w.night_temp == 15

    def test_temp_invalid_string(self):
        w = WeatherInfo(date="2025-06-01", day_temp="N/A", night_temp="--")
        assert w.day_temp == 0
        assert w.night_temp == 0

    def test_float_temp_converted_to_int(self):
        w = WeatherInfo(date="2025-06-01", day_temp=25.7, night_temp=15.2)
        assert w.day_temp == 25
        assert w.night_temp == 15


class TestTripPlan:
    """旅行计划模型"""

    def test_minimal_plan(self):
        plan = TripPlan(
            city="北京",
            start_date="2025-06-01",
            end_date="2025-06-02",
            days=[],
            overall_suggestions="祝你旅途愉快",
        )
        assert plan.city == "北京"
        assert plan.days == []

    def test_plan_with_budget(self):
        plan = TripPlan(
            city="北京",
            start_date="2025-06-01",
            end_date="2025-06-02",
            days=[],
            overall_suggestions="祝你旅途愉快",
            budget=Budget(total=1000),
        )
        assert plan.budget.total == 1000


class TestLocation:
    """坐标校验"""

    def test_valid_location(self):
        loc = Location(longitude=116.397, latitude=39.916)
        assert loc.longitude == 116.397

    def test_invalid_longitude(self):
        with pytest.raises(ValidationError):
            Location(longitude=200, latitude=39.916)

    def test_invalid_latitude(self):
        with pytest.raises(ValidationError):
            Location(longitude=116.397, latitude=100)
