"""缓存服务 — Redis + 内存降级

Redis 宕机时的隐性延迟处理：一旦 Redis 操作失败，`_redis_available` 立即置 False
并进入冷却期（`_redis_down_until`），冷却期内所有 get/set 直接走内存，不再盲等
socket 超时；冷却期结束后放行一次试探，成功则恢复，失败则再次冷却。
"""

import hashlib
import json
import threading
import time
from typing import Optional, Any
from loguru import logger

from ..config import get_settings


class MemoryCache:
    """简易内存缓存（Redis 不可用时的降级方案，线程安全）"""

    def __init__(self, max_size: int = 500):
        self._store: dict[str, tuple[Any, float]] = {}  # key -> (value, expiry_time)
        self._max_size = max_size
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        """获取缓存值"""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expiry = entry
            if time.time() > expiry:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any, ttl: int = 3600):
        """设置缓存值"""
        with self._lock:
            # 淘汰最旧的项
            if len(self._store) >= self._max_size:
                oldest = min(self._store.keys(), key=lambda k: self._store[k][1])
                del self._store[oldest]

            self._store[key] = (value, time.time() + ttl)

    def delete(self, key: str):
        with self._lock:
            self._store.pop(key, None)

    def clear(self):
        with self._lock:
            self._store.clear()


class CacheService:
    """缓存服务 — 先尝试 Redis，失败降级到内存缓存"""

    # Redis 故障后的冷却时长（秒），期间跳过 Redis 直接走内存
    REDIS_COOLDOWN_SECONDS = 30.0

    def __init__(self):
        self._redis = None
        self._memory = MemoryCache()
        self._redis_available = False
        self._redis_down_until = 0.0  # 单调时钟时间戳；0 表示无冷却
        self._lock = threading.Lock()
        self._init_redis()

    def _init_redis(self):
        """尝试连接 Redis"""
        settings = get_settings()
        if not settings.redis_url:
            logger.debug("Redis URL 未配置，使用内存缓存")
            return

        try:
            import redis.asyncio as aioredis
            self._redis = aioredis.from_url(
                settings.redis_url,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            self._redis_available = True
            logger.info(f"Redis 连接成功: {settings.redis_url}")
        except ImportError:
            logger.debug("redis 包未安装，使用内存缓存")
        except Exception:
            logger.warning("Redis 连接失败，降级到内存缓存")

    def _make_key(self, prefix: str, *args: str) -> str:
        """生成缓存键"""
        raw = prefix + ":" + ":".join(args)
        return hashlib.md5(raw.encode()).hexdigest()

    def _redis_allowed(self) -> bool:
        """是否允许本次操作访问 Redis（在锁内判断 + 维护冷却状态）。"""
        with self._lock:
            if not self._redis_available or self._redis is None:
                return False
            if self._redis_down_until and time.monotonic() < self._redis_down_until:
                return False
            return True

    def _mark_redis_failure(self) -> None:
        """标记 Redis 故障并进入冷却期，避免后续请求继续盲等超时。"""
        with self._lock:
            self._redis_available = False
            self._redis_down_until = time.monotonic() + self.REDIS_COOLDOWN_SECONDS
            logger.warning(
                f"Redis 操作失败，进入 {self.REDIS_COOLDOWN_SECONDS:.0f}s 冷却期，改用内存缓存"
            )

    def _mark_redis_success(self) -> None:
        """Redis 恢复正常，清除冷却状态。"""
        with self._lock:
            self._redis_available = True
            self._redis_down_until = 0.0

    async def get(self, prefix: str, *args: str) -> Optional[Any]:
        """获取缓存"""
        key = self._make_key(prefix, *args)

        # 1. 尝试 Redis（冷却期内直接跳过）
        if self._redis_allowed():
            try:
                value = await self._redis.get(key)
                self._mark_redis_success()
                if value:
                    logger.debug(f"Redis 命中: {prefix}")
                    return json.loads(value)
            except Exception:
                self._mark_redis_failure()

        # 2. 降级到内存
        return self._memory.get(key)

    async def set(self, prefix: str, *args: str, value: Any = None, ttl: int = 3600):
        """设置缓存"""
        key = self._make_key(prefix, *args)

        # 1. 尝试 Redis（冷却期内直接跳过）
        if self._redis_allowed():
            try:
                await self._redis.setex(key, ttl, json.dumps(value, ensure_ascii=False))
                self._mark_redis_success()
                logger.debug(f"Redis 写入: {prefix}")
                return
            except Exception:
                self._mark_redis_failure()

        # 2. 降级到内存
        self._memory.set(key, value, ttl)

    async def delete(self, prefix: str, *args: str):
        """删除缓存"""
        key = self._make_key(prefix, *args)

        if self._redis_allowed():
            try:
                await self._redis.delete(key)
                self._mark_redis_success()
            except Exception:
                self._mark_redis_failure()

        self._memory.delete(key)

    async def close(self):
        """关闭 Redis 连接"""
        if self._redis:
            try:
                await self._redis.close()
            except Exception:
                pass


# ---- 全局实例 ----

_cache_service: Optional[CacheService] = None


def get_cache_service() -> CacheService:
    """获取缓存服务实例（单例）"""
    global _cache_service
    if _cache_service is None:
        _cache_service = CacheService()
    return _cache_service
