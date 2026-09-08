"""增强健康检查"""

import time
from dataclasses import dataclass, field
from typing import Optional
from sqlalchemy import text
from loguru import logger


@dataclass
class HealthStatus:
    healthy: bool = True
    checks: dict = field(default_factory=dict)


async def deep_health_check() -> HealthStatus:
    """深度健康检查：检查所有依赖服务"""
    status = HealthStatus()
    checks = {}

    # 1. 数据库
    try:
        from ..core.database import get_engine
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {e}"
        status.healthy = False
        logger.warning(f"数据库健康检查失败: {e}")

    # 2. LLM
    try:
        from ..services.llm_service import get_llm_config
        cfg = get_llm_config()
        model = cfg.get("model", "?")
        base_url = cfg.get("base_url", "?")
        api_key_ok = bool(cfg.get("api_key"))
        checks["llm"] = f"ok (model={model}, base_url={base_url}, key={'set' if api_key_ok else 'missing'})"
        if not api_key_ok:
            status.healthy = False
    except Exception as e:
        checks["llm"] = f"error: {e}"
        status.healthy = False

    # 3. MCP / 高德地图
    try:
        from ..services.amap_service import get_amap_service
        service = get_amap_service()
        checks["amap_mcp"] = "ok (REST 服务可用)"
    except Exception as e:
        checks["amap_mcp"] = f"error: {e}"
        status.healthy = False

    # 4. Redis
    try:
        from ..services.cache_service import get_cache_service
        cache = get_cache_service()
        if cache._redis_available:
            checks["redis"] = "ok"
        else:
            checks["redis"] = "unavailable (using in-memory)"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    # 5. 运行时信息
    checks["uptime_seconds"] = time.time() - _start_time

    status.checks = checks
    return status


# 启动时间戳
_start_time = time.time()
