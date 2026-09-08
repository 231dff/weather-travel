"""FastAPI 中间件"""

import uuid
import time
from contextvars import ContextVar
from fastapi import Request
from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware


# 请求级别的 correlation ID（可在日志中追踪整个请求链路）
correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="")


class CorrelationIDMiddleware(BaseHTTPMiddleware):
    """为每个请求注入 Correlation ID（X-Request-ID）"""

    async def dispatch(self, request: Request, call_next):
        # 优先使用客户端传入的，否则生成一个新的
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:12]
        correlation_id_var.set(request_id)

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """请求/响应日志中间件"""

    async def dispatch(self, request: Request, call_next):
        start_time = time.perf_counter()

        response = await call_next(request)

        elapsed_ms = (time.perf_counter() - start_time) * 1000
        request_id = correlation_id_var.get() or "-"

        logger.info(
            f"{request.method} {request.url.path} → {response.status_code}",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            elapsed_ms=round(elapsed_ms, 1),
        )

        return response
