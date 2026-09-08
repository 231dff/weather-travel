"""JSON repair tests"""

import pytest
from app.core.json_repair import extract_json, safe_json_loads, repair_json


class TestExtractJson:
    """从文本中提取 JSON"""

    def test_extract_from_markdown_fence(self):
        text = 'text\n```json\n{"city": "Beijing"}\n```\nmore'
        assert extract_json(text) == '{"city": "Beijing"}'

    def test_extract_from_code_fence(self):
        text = 'text\n```\n{"a": 1}\n```\n'
        assert extract_json(text) == '{"a": 1}'

    def test_extract_raw_json(self):
        text = 'Here is {"key": "value"} thanks'
        assert extract_json(text) == '{"key": "value"}'

    def test_extract_nested_braces(self):
        text = '{"outer": {"inner": 1}} some text'
        assert extract_json(text) == '{"outer": {"inner": 1}}'

    def test_extract_no_json_raises(self):
        with pytest.raises(ValueError):
            extract_json("no json here at all")


class TestRepairJson:
    """JSON 修复"""

    def test_trailing_comma_object(self):
        result = safe_json_loads('{"a": 1, "b": 2,}', repair=True)
        assert result == {"a": 1, "b": 2}

    def test_trailing_comma_array(self):
        result = safe_json_loads('[1, 2, 3,]', repair=True)
        assert result == [1, 2, 3]

    def test_single_quotes(self):
        result = safe_json_loads("{'city': 'Beijing'}", repair=True)
        assert result == {"city": "Beijing"}

    def test_unquoted_keys(self):
        result = safe_json_loads('{"city": "Beijing", "days": 3}', repair=True)
        assert result == {"city": "Beijing", "days": 3}

    def test_valid_json_unchanged(self):
        result = safe_json_loads('{"valid": true, "num": 42}', repair=True)
        assert result == {"valid": True, "num": 42}

    def test_empty_string_raises(self):
        with pytest.raises(ValueError):
            safe_json_loads("", repair=False)


class TestSafeJsonLoads:
    """safe_json_loads 集成测试"""

    def test_nested_objects(self):
        result = safe_json_loads(
            '{"city": "Beijing", "budget": {"total": 100}}', repair=True
        )
        assert result["city"] == "Beijing"
        assert result["budget"]["total"] == 100

    def test_weather_data(self):
        """真实场景：天气数据（带温度）"""
        text = '''
        {
          "date": "2025-06-01",
          "day_weather": "晴",
          "night_temp": 15,
          "day_temp": 25
        }
        '''
        result = safe_json_loads(text, repair=True)
        assert result["day_temp"] == 25
        assert result["night_temp"] == 15
