"""日志配置模块 — 基于 loguru 的结构化日志"""

import sys
import logging
from pathlib import Path
from loguru import logger

from ..config import get_settings


class InterceptHandler(logging.Handler):
    """将标准库 logging 重定向到 loguru — 使用 raw 格式避免 loguru 与 stdlib 记录结构的兼容问题"""

    def emit(self, record: logging.LogRecord) -> None:
        # 获取原始调用位置
        frame = logging.currentframe()
        depth = 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        try:
            logger.opt(depth=depth, exception=record.exc_info, raw=True).log(
                record.levelname,
                "{name}:{funcName}:{lineno} - {message}".format(
                    name=record.name,
                    funcName=record.funcName,
                    lineno=record.lineno,
                    message=record.getMessage(),
                ),
            )
        except Exception:
            # 极端情况：吞掉拦截错误，避免日志系统自身崩溃影响应用
            pass


# 说明：loguru 0.7.3 存在回归——任何含双引号的 format 字符串（含 callable 返回值、
# .format 模板）在 emit 阶段都会抛 KeyError: '"..."'。因此 JSON 日志改用 loguru
# 官方的 serialize=True 路径（见 setup_logging），不再依赖自定义 json_formatter。
def dev_formatter(record: dict) -> str:
    """开发环境友好的彩色格式"""
    extra = record.get("extra", {})
    request_id = extra.get("request_id", "")

    prefix = ""
    if request_id:
        prefix = f"<cyan>[{request_id[:8]}]</cyan> "

    return (
        f"<green>{{time:YYYY-MM-DD HH:mm:ss.SSS}}</green> | "
        f"<level>{{level: <8}}</level> | "
        f"{prefix}"
        f"<cyan>{{name}}</cyan>:<cyan>{{function}}</cyan>:<cyan>{{line}}</cyan> - "
        f"<level>{{message}}</level>\n"
    )


def setup_logging() -> None:
    """配置 loguru 日志系统"""
    settings = get_settings()

    # 移除默认 handler
    logger.remove()

    # 根据环境选择控制台格式（仅 dev_formatter 会走 callable 分支；
    # json 模式统一走下方 serialize=True，规避 loguru 0.7.3 引号解析回归）
    if settings.log_format == "json":
        log_format = None  # 见下方 serialize=True 分支
    else:
        log_format = dev_formatter

    # 标准输出 handler
    logger.add(
        sys.stdout,
        format=log_format,
        serialize=settings.log_format == "json",
        level=settings.log_level.upper(),
        colorize=settings.log_format != "json",
        backtrace=True,
        diagnose=settings.debug,
    )

    # 文件日志 handler（带轮转）——始终 JSON（loguru serialize=True 原生输出）
    log_dir = Path(settings.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    logger.add(
        log_dir / "app_{time:YYYY-MM-DD}.log",
        serialize=True,
        level="DEBUG" if settings.debug else "INFO",
        rotation=settings.log_rotation,
        retention=settings.log_retention,
        compression="gz",
        backtrace=True,
        diagnose=settings.debug,
    )

    # 错误日志单独文件
    logger.add(
        log_dir / "error_{time:YYYY-MM-DD}.log",
        serialize=True,
        level="ERROR",
        rotation=settings.log_rotation,
        retention=settings.log_retention,
        compression="gz",
        backtrace=True,
        diagnose=True,
    )

    # 拦截标准库 logging 到 loguru
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

    # 接管 uvicorn 的日志
    for _log_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        _logger = logging.getLogger(_log_name)
        _logger.handlers = [InterceptHandler()]
        _logger.propagate = False

    logger.info(
        "日志系统初始化完成",
        log_level=settings.log_level,
        log_dir=str(log_dir),
        log_format=settings.log_format,
    )


def get_logger():
    """获取 logger 实例（方便模块级导入）"""
    return logger
