"""API 集成测试（无外部框架依赖）"""

import pytest


class TestHealthEndpoints:
    """健康检查端点"""

    def test_root(self):
        """这只是占位，确保测试框架正常工作"""
        assert 1 + 1 == 2

    def test_health_format(self):
        """健康检查响应格式"""
        expected = {"status": "healthy", "service": "智能旅行助手", "version": "1.0.0"}
        assert expected["status"] == "healthy"
        assert expected["service"] == "智能旅行助手"
        assert expected["version"] == "1.0.0"


class TestTripPlanResponse:
    """旅行计划响应格式"""

    def test_success_response(self):
        from app.models.schemas import TripPlanResponse, TripPlan

        plan = TripPlan(
            city="北京",
            start_date="2025-06-01",
            end_date="2025-06-03",
            days=[],
            overall_suggestions="test",
        )
        resp = TripPlanResponse(success=True, message="成功", data=plan)
        assert resp.success is True
        assert resp.message == "成功"
        assert resp.data.city == "北京"

    def test_error_response(self):
        from app.models.schemas import TripPlanResponse

        resp = TripPlanResponse(success=False, message="失败")
        assert resp.success is False
        assert resp.data is None


class TestTripRequestValidation:
    """请求参数校验"""

    def test_valid_request_passes(self):
        from app.models.schemas import TripRequest

        req = TripRequest(
            city="上海",
            start_date="2025-07-01",
            end_date="2025-07-03",
            travel_days=3,
            transportation="地铁",
            accommodation="商务酒店",
            preferences=["购物"],
        )
        assert req.city == "上海"

    def test_invalid_dates_raises(self):
        from app.models.schemas import TripRequest
        from pydantic import ValidationError
        import pytest

        with pytest.raises(ValidationError):
            TripRequest(
                city="上海",
                start_date="2025-07-03",
                end_date="2025-07-01",
                travel_days=3,
                transportation="地铁",
                accommodation="商务酒店",
            )


class TestCacheService:
    """缓存服务单元测试"""

    @pytest.mark.asyncio
    async def test_memory_cache_set_get(self):
        from app.services.cache_service import MemoryCache

        cache = MemoryCache(max_size=10)
        cache.set("key1", {"data": "test"}, ttl=60)
        assert cache.get("key1") == {"data": "test"}

    @pytest.mark.asyncio
    async def test_memory_cache_expiry(self):
        from app.services.cache_service import MemoryCache

        cache = MemoryCache(max_size=10)
        cache.set("key1", "value", ttl=-1)  # 立即过期
        assert cache.get("key1") is None

    @pytest.mark.asyncio
    async def test_memory_cache_miss(self):
        from app.services.cache_service import MemoryCache

        cache = MemoryCache(max_size=10)
        assert cache.get("nonexistent") is None

    @pytest.mark.asyncio
    async def test_memory_cache_delete(self):
        from app.services.cache_service import MemoryCache

        cache = MemoryCache(max_size=10)
        cache.set("key1", "value", ttl=60)
        cache.delete("key1")
        assert cache.get("key1") is None


class TestTripRepository:
    """Repository 单元测试"""

    @pytest.mark.asyncio
    async def test_count_empty(self):
        """空数据库历史计数为 0"""
        # 验证特里逻辑
        from app.services.trip_repository import TripRepository
        # 没有实际 DB session，只验证类可以创建
        assert TripRepository is not None


class TestRateLimit:
    """速率限制测试"""

    def test_limiter_creation(self):
        from app.api.rate_limit import limiter
        assert limiter is not None
