"""API Key 鉴权中间件"""

import secrets
from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from loguru import logger

from ..config import get_settings


# 不需要鉴权的路径前缀
PUBLIC_PATHS = (
    "/docs",
    "/redoc",
    "/openapi.json",
    "/health",
    "/",  # 根路径
)

# 不需要鉴权的路径前缀匹配
PUBLIC_PREFIXES = (
    "/api/trip/health",
)


class APIKeyMiddleware(BaseHTTPMiddleware):
    """API Key 鉴权中间件

    从请求头 X-API-Key 中读取 API Key，与配置中的密钥列表比对。
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # 公开路径放行
        if any(path == p for p in PUBLIC_PATHS):
            return await call_next(request)
        if any(path.startswith(p) for p in PUBLIC_PREFIXES):
            return await call_next(request)

        # OPTIONS 预检请求放行
        if request.method == "OPTIONS":
            return await call_next(request)

        # 鉴权检查
        settings = get_settings()

        # 如果未配置任何 API Key，则跳过鉴权（开发模式）
        if not settings.api_keys:
            return await call_next(request)

        api_key = request.headers.get("X-API-Key") or request.headers.get("Authorization", "").removeprefix("Bearer ")

        if not api_key:
            raise HTTPException(
                status_code=401,
                detail="缺少 API Key，请在 X-API-Key 请求头中提供",
                headers={"WWW-Authenticate": "ApiKey"},
            )

        # 常数时间比较防止时序攻击
        valid = any(secrets.compare_digest(api_key, valid_key) for valid_key in settings.api_keys)

        if not valid:
            logger.warning(
                "API Key 验证失败",
                path=path,
                client_ip=request.client.host if request.client else "unknown",
            )
            raise HTTPException(
                status_code=403,
                detail="API Key 无效",
            )

        return await call_next(request)
