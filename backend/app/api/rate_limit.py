"""速率限制 — 共享 limiter 实例

注意：slowapi.Limiter 初始化时会通过 starlette.Config 读取当前目录的 .env 文件。
在 Windows 中文环境下，默认编码为 cp936，可能无法读取 UTF-8 的 .env 文件。
这里做了一层保护以确保初始化成功。
"""

from typing import Optional
from slowapi import Limiter
from slowapi.util import get_remote_address

_limiter: Optional[Limiter] = None


def _create_limiter() -> Limiter:
    """创建 Limiter 实例，兼容 Windows 编码问题"""
    import builtins

    # starlette.Config 在读取 .env 时不指定 encoding，在中文 Windows 上会失败。
    # 这里临时修改 open() 的默认编码以兼容 UTF-8 .env 文件
    _orig_open = builtins.open

    def _patched_open(file, mode="r", *args, **kwargs):
        if file == ".env" and "b" not in mode and "encoding" not in kwargs:
            kwargs["encoding"] = "utf-8"
        return _orig_open(file, mode, *args, **kwargs)

    try:
        builtins.open = _patched_open
        return Limiter(
            key_func=get_remote_address,
            default_limits=["60/minute"],
            headers_enabled=True,
        )
    finally:
        builtins.open = _orig_open


def get_limiter() -> Limiter:
    """获取 limiter 单例"""
    global _limiter
    if _limiter is None:
        _limiter = _create_limiter()
    return _limiter


# 模块级别名，方便使用 @limiter.limit() 装饰器
limiter = get_limiter()
