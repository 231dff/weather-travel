"""旅行规划 API 路由"""

import time
from fastapi import APIRouter, HTTPException, Request, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger
from slowapi.util import get_remote_address

from ...models.schemas import TripRequest, TripPlanResponse, TripPlan
from ...agents.trip_planner_agent import get_trip_planner_agent
from ...services.trip_repository import TripRepository
from ...services.cache_service import get_cache_service
from ...core.database import get_db
from ..rate_limit import limiter

router = APIRouter(prefix="/trip", tags=["旅行规划"])

# 成功计划的缓存 TTL（秒）。行程生成是重计算（4 个 LLM Agent），
# 相同请求直接命中缓存可把延迟从数秒/数十秒降到毫秒级。
_PLAN_CACHE_TTL = 1800


def _plan_cache_key(body: TripRequest) -> tuple[str, str, str]:
    """由请求参数生成缓存键，含偏好排序，保证命中内容与请求一致。"""
    prefs = ",".join(sorted(body.preferences)) if body.preferences else ""
    return (
        "trip_plan",
        body.city,
        f"{body.start_date}|{body.end_date}|{body.travel_days}|{body.transportation}|{body.accommodation}|{prefs}|{body.free_text_input or ''}",
    )


# ---- 核心：生成计划 ----

@router.post(
    "/plan",
    response_model=TripPlanResponse,
    summary="生成旅行计划",
    description="根据用户输入的旅行需求,生成详细的旅行计划",
)
async def plan_trip(
    body: TripRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """生成旅行计划（非流式版本，自动持久化）"""
    client_ip = get_remote_address(request)
    start_time = time.perf_counter()

    try:
        logger.info(
            "收到旅行规划请求",
            city=body.city,
            days=body.travel_days,
            client_ip=client_ip,
        )

        # 结果缓存：命中则直接返回，跳过整条 Agent 流水线
        cache = get_cache_service()
        cached = await cache.get(*_plan_cache_key(body))
        if cached is not None:
            logger.info("旅行计划缓存命中", city=body.city)
            return TripPlanResponse(
                success=True,
                message="旅行计划生成成功（缓存）",
                data=TripPlan(**cached),
            )

        agent = get_trip_planner_agent()
        trip_plan = await agent.plan_trip(body)
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        # 持久化到数据库
        try:
            repo = TripRepository(db)
            req_record = await repo.save_request(body, client_ip)
            status = "completed" if trip_plan.budget else "fallback"
            await repo.save_plan(req_record, trip_plan, elapsed_ms, status)
            logger.debug(f"计划已持久化: id={req_record.id}")
        except Exception:
            logger.exception("持久化失败（不影响响应）")

        # 仅缓存成功计划（有预算说明各步数据齐全），降级/后备计划不缓存
        if trip_plan.budget:
            try:
                await cache.set(
                    *_plan_cache_key(body),
                    value=trip_plan.model_dump(),
                    ttl=_PLAN_CACHE_TTL,
                )
            except Exception:
                logger.warning("旅行计划缓存写入失败（不影响响应）")

        logger.info("旅行计划生成成功", elapsed_ms=elapsed_ms)
        return TripPlanResponse(
            success=True,
            message="旅行计划生成成功",
            data=trip_plan,
        )

    except Exception:
        logger.exception("生成旅行计划失败")
        raise HTTPException(
            status_code=500,
            detail="生成旅行计划失败，请稍后重试",
        )


@router.post(
    "/plan/stream",
    summary="生成旅行计划 (SSE 流式)",
    description="实时推送 Agent 各步骤进度，SSE 协议",
)
async def plan_trip_stream(body: TripRequest, request: Request):
    """生成旅行计划 — SSE 流式版本"""
    client_ip = get_remote_address(request)
    logger.info(
        "收到流式旅行规划请求",
        city=body.city,
        days=body.travel_days,
        client_ip=client_ip,
    )

    async def event_generator():
        agent = get_trip_planner_agent()
        try:
            async for event in agent.plan_trip_streaming(body):
                yield event.to_sse()
        except Exception:
            logger.exception("流式生成过程中出错")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---- 历史记录 ----

@router.get(
    "/history",
    summary="历史旅行计划",
    description="获取历史旅行计划列表",
)
async def list_history(
    city: str = Query("", description="按城市筛选"),
    limit: int = Query(20, ge=1, le=100, description="每页数量"),
    offset: int = Query(0, ge=0, description="偏移量"),
    db: AsyncSession = Depends(get_db),
):
    """获取历史旅行计划列表"""
    repo = TripRepository(db)
    plans = await repo.list_history(city=city, limit=limit, offset=offset)
    total = await repo.count_history(city=city)

    return {
        "success": True,
        "data": [
            {
                "id": p.id,
                "city": p.city,
                "start_date": p.start_date,
                "end_date": p.end_date,
                "status": p.status,
                "budget_total": p.budget_total,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in plans
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/plan/{plan_id}",
    summary="查看历史计划详情",
    description="按 ID 获取历史旅行计划详细信息",
)
async def get_plan_detail(
    plan_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取单个历史计划详情"""
    repo = TripRepository(db)
    plan = await repo.get_plan(plan_id)

    if not plan:
        raise HTTPException(status_code=404, detail="计划不存在")

    return {
        "success": True,
        "data": plan.plan_data.copy(),
        "meta": {
            "id": plan.id,
            "status": plan.status,
            "generation_time_ms": plan.generation_time_ms,
            "created_at": plan.created_at.isoformat() if plan.created_at else None,
        },
    }


@router.delete(
    "/plan/{plan_id}",
    summary="删除历史计划",
    description="删除指定的历史旅行计划",
)
async def delete_plan(
    plan_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除历史计划"""
    repo = TripRepository(db)
    deleted = await repo.delete_plan(plan_id)

    if not deleted:
        raise HTTPException(status_code=404, detail="计划不存在")

    return {"success": True, "message": "已删除"}


# ---- 健康检查 ----

@router.get(
    "/health",
    summary="健康检查",
    description="检查旅行规划服务是否正常",
)
async def health_check():
    """健康检查"""
    try:
        planner = get_trip_planner_agent()
        return {
            "status": "healthy",
            "service": "trip-planner",
            "agents": [
                planner.attraction_agent.name,
                planner.weather_agent.name,
                planner.hotel_agent.name,
                planner.planner_agent.name,
            ],
        }
    except Exception as e:
        logger.error(f"旅行规划服务健康检查失败: {e}")
        raise HTTPException(status_code=503, detail=f"服务不可用: {str(e)}")


# ---- 可观测性：轨迹与熔断器审计 ----

@router.get(
    "/circuit-breaker",
    summary="熔断器状态",
    description="查看各 Agent 步骤的熔断器当前状态",
)
async def circuit_breaker_status():
    """返回所有受保护步骤的熔断器快照"""
    from ...agents.trip_planner_agent import get_circuit_breaker

    breaker = get_circuit_breaker()
    names = ["attractions", "weather", "hotels", "planning"]
    return {
        "success": True,
        "data": [breaker.snapshot(n) for n in names],
    }


@router.get(
    "/trajectory/{run_id}",
    summary="运行轨迹审计",
    description="按 run_id 读取一次运行的完整 JSONL 轨迹（用于调试与回放）",
)
async def get_trajectory(run_id: str):
    """读取一次运行的轨迹记录"""
    from pathlib import Path
    from ...core.trajectory import read_trajectory
    from ...config import get_settings

    settings = get_settings()
    path = Path(settings.trajectory_dir) / f"run_{run_id}.jsonl"
    events = read_trajectory(path)

    if not events:
        raise HTTPException(status_code=404, detail="轨迹不存在或为空")

    return {
        "success": True,
        "data": {
            "run_id": run_id,
            "event_count": len(events),
            "events": events,
        },
    }
