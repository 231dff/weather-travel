"""JSON 修复工具 — 处理 LLM 输出的常见 JSON 格式错误"""

import json
import re
from loguru import logger


def repair_json(json_str: str) -> str:
    """
    尝试修复 LLM 常见 JSON 错误：
    - 尾部逗号: {"a": 1,} -> {"a": 1}
    - 单引号: {'a': 1} -> {"a": 1}
    - 无引号的 key: {a: 1} -> {"a": 1}
    - 注释: // comment 或 /* comment */
    - 缺少逗号: 行间缺少逗号分隔符
    """
    if not json_str or not json_str.strip():
        raise ValueError("空 JSON 字符串")

    original = json_str
    json_str = json_str.strip()

    # 移除 markdown 代码块标记
    json_str = _strip_markdown_fences(json_str)

    # 1. 移除注释
    json_str = _remove_comments(json_str)

    # 2. 修复尾部逗号
    json_str = _remove_trailing_commas(json_str)

    # 3. 修复单引号为双引号（但要保留字符串内部的引号）
    json_str = _fix_quotes(json_str)

    # 4. 修复无引号的 key
    json_str = _fix_unquoted_keys(json_str)

    # 5. 修复缺少逗号的情况（如两行紧邻的字符串）
    json_str = _fix_missing_commas(json_str)

    if json_str != original:
        logger.debug("JSON 已修复", original_preview=original[:100], repaired_preview=json_str[:100])

    return json_str


def extract_json(text: str) -> str:
    """从任意文本中提取 JSON 内容"""
    # 方法1: 从 ```json ... ``` 代码块提取
    if "```json" in text:
        start = text.find("```json") + 7
        end = text.find("```", start)
        if end != -1:
            return text[start:end].strip()

    # 方法2: 从 ``` ... ``` 代码块提取
    if "```" in text:
        start = text.find("```") + 3
        end = text.find("```", start)
        if end != -1:
            return text[start:end].strip()

    # 方法3: 找到最外层 JSON 对象
    return _extract_outermost_json(text)


def safe_json_loads(text: str, repair: bool = True) -> dict:
    """安全解析 JSON，失败时尝试修复"""
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        if not repair:
            raise

    # 尝试修复后重新解析
    try:
        repaired = repair_json(text)
        return json.loads(repaired)
    except json.JSONDecodeError:
        logger.exception(f"JSON 修复后仍无法解析: {text[:200]}")
        raise


# ---- 内部辅助函数 ----

def _strip_markdown_fences(s: str) -> str:
    """剥离 markdown 代码围栏标记"""
    if s.startswith("```"):
        s = re.sub(r"^```\w*\n?", "", s)
    if s.endswith("```"):
        s = s[:-3].strip()
    return s


def _remove_comments(s: str) -> str:
    """移除 // 和 /* */ 注释（注意字符串内的不处理）"""
    # 移除单行注释
    s = re.sub(r"//[^\n]*", "", s)
    # 移除块注释
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.DOTALL)
    return s


def _remove_trailing_commas(s: str) -> str:
    """移除 JSON 中的尾部逗号"""
    # 对象中的尾部逗号: ,}
    s = re.sub(r",\s*}", "}", s)
    # 数组中的尾部逗号: ,]
    s = re.sub(r",\s*\]", "]", s)
    return s


def _fix_quotes(s: str) -> str:
    """修复单引号为双引号"""
    # 简单策略：将 JSON key 或 value 外层的单引号替换为双引号
    # 更稳健的做法是字符级解析，这里用简化的启发式方法
    result = []
    in_string = False
    string_char = None
    i = 0

    while i < len(s):
        c = s[i]
        if not in_string:
            if c in ("'", '"'):
                in_string = True
                string_char = c
                result.append('"')  # 统一用双引号
            else:
                result.append(c)
        else:
            if c == "\\" and i + 1 < len(s):
                result.append(c)
                result.append(s[i + 1])
                i += 1
            elif c == string_char:
                in_string = False
                string_char = None
                result.append('"')
            else:
                result.append(c)
        i += 1

    return "".join(result)


def _fix_unquoted_keys(s: str) -> str:
    """给无引号的对象 key 加双引号"""
    def _replace(m: re.Match) -> str:
        g = m.groups()
        # group(0)=完整匹配, group(1)=前缀(\{ 或 ,\s*), group(2)=key 名
        return g[0] + '"' + g[1] + '"' + ':'

    return re.sub(r'(\{|\,\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s*:', _replace, s)


def _fix_missing_commas(s: str) -> str:
    """修复行间缺少的逗号"""
    # 两个挨着的字符串值之间加逗号: "value1"\n"value2"
    s = re.sub(r'"\s*\n\s*"', '",\n"', s)
    # 数字后跟字符串
    s = re.sub(r'(\d)\s*\n\s*"', r'\1,\n"', s)
    return s


def _extract_outermost_json(text: str) -> str:
    """提取最外层 { ... } JSON 对象"""
    start = text.find("{")
    if start == -1:
        raise ValueError("文本中未找到 JSON 对象")

    # 用计数器追踪嵌套层级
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
        if c == '"' and not escape:
            in_string = not in_string
            continue
        if in_string:
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]

    raise ValueError("JSON 对象未正确闭合")
