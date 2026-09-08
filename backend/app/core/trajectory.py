"""轨迹持久化（Trajectory）— 可观测性 & Agent 状态栏

对应《AI Agents 深入解析》第 2.6 节（Agent 状态栏）与第 10.4.2 节（轨迹持久化）：

    - 状态栏：把隐式的运行状态（进度、工具调用计数、失败次数）显式注入上下文末尾，
      让模型能「瞥一眼」就知道当前运行到哪一步，弥补模型无法主动归纳隐式状态的不足。
    - 轨迹持久化：把每一步事件追加写入 JSONL 文件（只增不改），
      使一次运行可审计、可回放、可在崩溃后恢复——类比数据库的预写日志（WAL）。

本模块不依赖任何 Agent 框架，仅用标准库 + loguru，便于单测。
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from loguru import logger


# ---- 轨迹写入 ----

class TrajectoryRecorder:
    """一次运行（run）的 JSONL 轨迹记录器。"""

    def __init__(self, log_dir: str | Path, run_id: Optional[str] = None):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self._path = self.log_dir / f"run_{self.run_id}.jsonl"
        self._written = 0

    @property
    def path(self) -> Path:
        return self._path

    def record(
        self,
        step: str,
        status: str,
        message: str = "",
        **detail: Any,
    ) -> None:
        """追加一条事件。

        status 建议使用统一词汇：running / completed / error / skipped。
        """
        event = {
            "ts": time.time(),
            "run_id": self.run_id,
            "step": step,
            "status": status,
            "message": message,
            **detail,
        }
        try:
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
            self._written += 1
        except OSError:
            # 轨迹写失败绝不应影响主流程
            logger.warning("轨迹写入失败", run_id=self.run_id, path=str(self._path))


def read_trajectory(path: str | Path) -> list[dict]:
    """读取并解析一个 JSONL 轨迹文件（供审计端点 / 调试用）。"""
    events: list[dict] = []
    p = Path(path)
    if not p.exists():
        return events

    with p.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


# ---- Agent 状态栏 ----

def build_status_bar(entries: list[tuple[str, str, str]]) -> str:
    """构建紧凑的 Agent 状态栏，注入规划 Agent 的上下文末尾。

    Args:
        entries: [(step, status, message), ...]，例如
            [("attractions", "completed", "12 个景点"),
             ("weather", "running", "查询中")]

    Returns:
        一段 markdown 格式的状态摘要，置于上下文末尾（追加不破坏 KV Cache 前缀）。
    """
    if not entries:
        return ""

    lines = ["## 运行状态栏", "以下是与本任务相关的上游执行状态（供你参考，不要臆造其中未给出的数据）："]
    for step, status, message in entries:
        icon = {"completed": "✅", "running": "⏳", "error": "⚠️", "skipped": "⊘"}.get(status, "•")
        lines.append(f"- {icon} `{step}`（{status}）{(': ' + message) if message else ''}")
    return "\n".join(lines)


def summarize_steps(steps: dict[str, str]) -> list[tuple[str, str, str]]:
    """从 {step: status} 映射生成状态栏条目（便捷封装）。"""
    return [(k, v, "") for k, v in steps.items()]
