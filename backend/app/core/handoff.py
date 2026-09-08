"""Agent 间结构化交接（Handoff）解析

对应《AI Agents 深入解析》第 10 章：多 Agent 之间应通过「结构化的数据接口」
交换信息，而非传递裸文本（裸文本会导致「错误的级联放大」）。

本模块提供把 Agent 文本响应解析为 list[dict] 的确定性逻辑，
不依赖任何 Agent 框架，便于独立单测。
"""

from __future__ import annotations

from loguru import logger

from .json_repair import safe_json_loads


def _extract_outermost_json_value(text: str) -> str:
    """提取最外层的 JSON 值（对象或数组），正确追踪嵌套与字符串。

    比 json_repair.extract_json 更强：后者只找第一个 `{`，会截断顶层数组。
    """
    text = text.strip()

    # 剥离 markdown 代码围栏
    if text.startswith("```"):
        lines = text.split("\n")
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    # 找到第一个 { 或 [
    start = -1
    for i, ch in enumerate(text):
        if ch in "{[":
            start = i
            break
    if start == -1:
        raise ValueError("文本中未找到 JSON 值")

    pairs = {"{": "}", "[": "]"}
    open_ch = text[start]
    close_ch = pairs[open_ch]

    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        c = text[i]
        if escape:
            escape = False
            continue
        if c == "\\":
            escape = True
            continue
        if c == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return text[start : i + 1]

    raise ValueError("JSON 值未正确闭合")


def parse_list_response(response: str) -> list[dict]:
    """把 Agent 的文本响应解析为 list[dict]（结构化交接）。

    兼容三种情况：
        1. 纯 JSON 数组：[{...}, {...}]
        2. 被包裹在单个对象里：{"attractions": [...]}
        3. 嵌套在 markdown 代码块中的 JSON
    """
    if not response:
        return []

    try:
        json_str = _extract_outermost_json_value(response)
        data = safe_json_loads(json_str, repair=True)
    except Exception:
        logger.warning(f"Agent 输出无法解析为 JSON，前 200 字符: {response[:200]}")
        return []

    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]

    if isinstance(data, dict):
        # 可能是 {"attractions": [...]} 这类包裹
        for value in data.values():
            if isinstance(value, list):
                return [d for d in value if isinstance(d, dict)]
        # 或者整个 dict 本身就是单条记录
        return [data]

    return []

