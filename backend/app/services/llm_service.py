"""LLM服务模块

AutoGen v0.2 通过 OpenAI 兼容协议接入 LLM，无需直接实例化客户端；
这里统一暴露 llm_config 的构造入口。
"""

from ..config import get_settings


def get_llm_config() -> dict:
    """获取 AutoGen 的 llm_config（OpenAI 兼容协议，支持 qwen/通义）。

    供 AssistantAgent(llm_config=...) 使用。
    """
    return get_settings().get_autogen_llm_config()
