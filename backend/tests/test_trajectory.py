"""轨迹持久化与结构化交接解析单元测试（无外部框架依赖）"""

import json
from pathlib import Path
from app.core.trajectory import TrajectoryRecorder, read_trajectory, build_status_bar
from app.core.handoff import parse_list_response


class TestTrajectoryRecorder:
    def test_record_and_read(self, tmp_path):
        rec = TrajectoryRecorder(tmp_path, run_id="abc123")
        rec.record("attractions", "running", "搜索景点")
        rec.record("attractions", "completed", "完成", count=5)

        events = read_trajectory(rec.path)
        assert len(events) == 2
        assert events[0]["step"] == "attractions"
        assert events[0]["status"] == "running"
        assert events[1]["count"] == 5
        assert events[1]["run_id"] == "abc123"

    def test_read_missing_returns_empty(self, tmp_path):
        assert read_trajectory(tmp_path / "nope.jsonl") == []

    def test_read_skips_corrupt_lines(self, tmp_path):
        rec = TrajectoryRecorder(tmp_path, run_id="x")
        rec.record("a", "completed", "ok")
        with rec.path.open("a", encoding="utf-8") as f:
            f.write("{not valid json}\n")
        events = read_trajectory(rec.path)
        # 只有合法的 1 条被解析
        assert len(events) == 1


class TestStatusBar:
    def test_build_status_bar(self):
        bar = build_status_bar([
            ("attractions", "completed", "12 个景点"),
            ("weather", "error", ""),
        ])
        assert "运行状态栏" in bar
        assert "attractions" in bar
        assert "weather" in bar

    def test_empty(self):
        assert build_status_bar([]) == ""


class TestParseListResponse:
    def test_plain_array(self):
        out = parse_list_response('[{"name": "a"}, {"name": "b"}]')
        assert len(out) == 2

    def test_wrapped_object(self):
        out = parse_list_response('{"attractions": [{"name": "a"}]}')
        assert len(out) == 1
        assert out[0]["name"] == "a"

    def test_markdown_fence(self):
        out = parse_list_response('```json\n[{"name": "a"}]\n```')
        assert len(out) == 1

    def test_empty_string(self):
        assert parse_list_response("") == []

    def test_garbage(self):
        assert parse_list_response("这不是 JSON") == []
