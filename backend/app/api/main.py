"""FastAPI 主应用 — 含速率限制"""

from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError
from loguru import logger
from slowapi.errors import RateLimitExceeded

from ..config import get_settings, validate_config, config_snapshot
from ..core.middleware import CorrelationIDMiddleware, RequestLoggingMiddleware
from ..core.auth import APIKeyMiddleware
from ..core.exception_handlers import (
    http_exception_handler,
    validation_exception_handler,
    generic_exception_handler,
)
from ..core.logging_config import setup_logging
from .rate_limit import limiter
from .routes import trip, poi, map as map_routes

# 兼容旧 slowapi 的异常处理函数名
from slowapi import _rate_limit_exceeded_handler  # noqa


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # ---- 启动 ----
    setup_logging()

    logger.info("=" * 50)
    logger.info("应用启动中...")

    settings = get_settings()
    snapshot = config_snapshot()
    for key, value in snapshot.items():
        logger.info(f"  {key}: {value}")

    try:
        validate_config()
        logger.info("配置验证通过 ✓")
    except ValueError as e:
        logger.error(f"配置验证失败: {e}")
        raise

    # 初始化数据库表
    try:
        from ..core.database import init_db
        await init_db()
        logger.info("数据库初始化完成 ✓")
    except Exception as e:
        logger.warning(f"数据库初始化跳过: {e}")

    try:
        default_count = str(limiter._default_limits[0]).split("/")[0] if limiter._default_limits else "?"
    except (AttributeError, TypeError):
        default_count = "60"
    logger.info(f"API 文档: http://{settings.host}:{settings.port}/docs")
    logger.info(f"速率限制: {default_count}/min (default)")
    logger.info("=" * 50)

    yield

    # ---- 关闭 ----
    try:
        from ..core.database import close_db
        await close_db()
    except Exception:
        pass
    logger.info("应用正在关闭...")


# ---- 创建 FastAPI 应用 ----
settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="基于 AutoGen 框架的智能旅行规划助手 API",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# 绑定速率限制器到 app 状态
app.state.limiter = limiter

# ---- 速率限制异常处理器 ----
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ---- CORS 中间件 ----
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- 自定义中间件 （后添加的先执行，顺序: Auth -> Logging -> CorrelationID） ----
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(CorrelationIDMiddleware)
app.add_middleware(APIKeyMiddleware)

# ---- 全局异常处理器 ----
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(ValidationError, validation_exception_handler)
app.add_exception_handler(Exception, generic_exception_handler)

# ---- 注册业务路由 ----
app.include_router(trip.router, prefix="/api")
app.include_router(poi.router, prefix="/api")
app.include_router(map_routes.router, prefix="/api")


# ---- 根路径 & 健康检查 ----
@app.get("/")
async def root():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "environment": settings.environment,
        "docs": "/docs",
    }


@app.get("/health")
@limiter.exempt
async def health():
    """全局健康检查（快速）"""
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version,
    }


@app.get("/health/deep")
@limiter.exempt
async def health_deep():
    """深度健康检查：检查所有依赖"""
    from ..core.health import deep_health_check
    result = await deep_health_check()
    return {
        "status": "healthy" if result.healthy else "degraded",
        "service": settings.app_name,
        "checks": result.checks,
    }


# ---- 速率限制状态查询 ----
@app.get("/api/limits")
async def rate_limit_info(request: Request):
    """查看当前速率限制状态"""
    from slowapi.util import get_remote_address

    return {
        "default_limits": [str(limit) for limit in limiter._default_limits],
        "client_ip": get_remote_address(request),
    }


# ---- Prometheus 指标 ----
@app.get("/metrics")
async def metrics():
    """Prometheus 格式的监控指标"""
    from ..core.metrics import get_metrics
    return Response(content=get_metrics(), media_type="text/plain; charset=utf-8")


# ---- 直接运行入口 ----
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_config=None,
    )
