"""护栏（Guardrails）— Harness「约束」层的输入/输出侧防护

对应《AI Agents 深入解析》1.2.6 节的分层护栏：
    - 输入侧：长度上限、控制字符清洗（确定性、基于规则，不依赖 LLM 判断）
    - 输出侧：PII 过滤（身份证号 / 手机号 / 银行卡号），防止不必要的隐私泄露

设计要点（书中反复强调）：验证只看「结构化数据」，不信任模型自由生成的文本，
因为提示注入可以操纵模型输出。因此本模块全部采用确定性正则 / 规则匹配，
不用任何 LLM 参与。
"""

from __future__ import annotations

import re
from typing import Optional


# ---- 输入侧：确定性约束 ----

def sanitize_free_text(text: str, max_length: int = 2000) -> str:
    """清洗用户自由文本：去除控制字符 + 截断到上限。

    Pydantic 的 max_length 已经做了硬限制，这里再兜底一次：
    控制字符（\x00-\x08 等）可能干扰日志解析，一律替换为空格。
    """
    if not text:
        return ""
    # 保留 \t \n \r，其余控制字符替换为空格
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    return cleaned[:max_length]


def is_within_limit(text: Optional[str], max_length: int) -> bool:
    """长度是否在允许范围内（空值视为通过，交由上层校验处理）。"""
    return text is None or len(text) <= max_length


# ---- 输出侧：PII 过滤 ----

# 中国大陆身份证号（18 位，含 X 校验位）
_CN_ID_PATTERN = re.compile(r"\b\d{17}[\dXx]\b")
# 中国大陆手机号（1 开头 11 位）
_CN_PHONE_PATTERN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
# 银行卡号（13-19 位连续数字，简化启发式）
_BANK_CARD_PATTERN = re.compile(r"(?<!\d)\d{13,19}(?!\d)")


def redact_pii(text: str) -> str:
    """对文本中的身份证号 / 手机号 / 银行卡号做脱敏替换。

    - 手机号：保留前 3 后 4 位，中间打星
    - 身份证号：保留前 6 后 4 位
    - 银行卡号：保留前 4 后 4 位
    """
    if not text:
        return text

    def _mask_phone(m: re.Match) -> str:
        v = m.group()
        return f"{v[:3]}****{v[-4:]}"

    def _mask_id(m: re.Match) -> str:
        v = m.group()
        return f"{v[:6]}********{v[-4:]}"

    def _mask_card(m: re.Match) -> str:
        v = m.group()
        return f"{v[:4]} **** **** {v[-4:]}"

    # 先脱敏身份证（最长的连续数字），避免被银行卡/手机号规则截断
    text = _CN_ID_PATTERN.sub(_mask_id, text)
    text = _CN_PHONE_PATTERN.sub(_mask_phone, text)
    text = _BANK_CARD_PATTERN.sub(_mask_card, text)
    return text


def redact_pii_in_plan(plan_dict: dict) -> dict:
    """对旅行计划中可能含 PII 的文本字段做脱敏。

    旅行计划的字段（描述、建议、地址等）通常不含 PII，但 LLM 可能把用户
    free_text 中的电话/证件号带进输出，因此对顶层建议与每日描述做一次过滤。
    """
    if not isinstance(plan_dict, dict):
        return plan_dict

    for key in ("overall_suggestions",):
        if isinstance(plan_dict.get(key), str):
            plan_dict[key] = redact_pii(plan_dict[key])

    for day in plan_dict.get("days", []) or []:
        if isinstance(day, dict):
            for key in ("description",):
                if isinstance(day.get(key), str):
                    day[key] = redact_pii(day[key])

    return plan_dict


def has_pii(text: str) -> bool:
    """检测文本是否包含疑似 PII（用于日志告警，不阻断）。"""
    if not text:
        return False
    return bool(
        _CN_ID_PATTERN.search(text)
        or _CN_PHONE_PATTERN.search(text)
        or _BANK_CARD_PATTERN.search(text)
    )
