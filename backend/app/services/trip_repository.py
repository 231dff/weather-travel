"""旅行计划 Repository — 封装数据库 CRUD"""

import time
from typing import Optional
from sqlalchemy import select, delete, func
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from ..models.db_models import TripRequestModel, TripPlanModel
from ..models.schemas import TripRequest, TripPlan


class TripRepository:
    """旅行计划持久化"""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ---- 保存 ----

    async def save_request(self, request: TripRequest, client_ip: str = "") -> TripRequestModel:
        """保存旅行请求"""
        import json

        record = TripRequestModel(
            city=request.city,
            start_date=request.start_date,
            end_date=request.end_date,
            travel_days=request.travel_days,
            transportation=request.transportation,
            accommodation=request.accommodation,
            preferences=json.dumps(request.preferences, ensure_ascii=False),
            free_text_input=request.free_text_input or "",
            client_ip=client_ip or "",
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def save_plan(
        self,
        request_record: TripRequestModel,
        plan: TripPlan,
        generation_time_ms: int,
        status: str = "completed",
    ) -> TripPlanModel:
        """保存旅行计划"""
        record = TripPlanModel(
            request_id=request_record.id,
            city=plan.city,
            start_date=plan.start_date,
            end_date=plan.end_date,
            plan_data=plan.model_dump(),
            overall_suggestions=plan.overall_suggestions,
            budget_total=plan.budget.total if plan.budget else None,
            status=status,
            generation_time_ms=generation_time_ms,
        )
        self.session.add(record)
        await self.session.flush()
        return record

    # ---- 查询 ----

    async def get_plan(self, plan_id: str) -> Optional[TripPlanModel]:
        """按 ID 获取计划"""
        result = await self.session.execute(
            select(TripPlanModel).where(TripPlanModel.id == plan_id)
        )
        return result.scalar_one_or_none()

    async def list_history(
        self, city: str = "", limit: int = 20, offset: int = 0
    ) -> list[TripPlanModel]:
        """列出历史计划"""
        stmt = select(TripPlanModel).order_by(TripPlanModel.created_at.desc())

        if city:
            stmt = stmt.where(TripPlanModel.city == city)

        stmt = stmt.limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count_history(self, city: str = "") -> int:
        """统计历史计划数量"""
        stmt = select(func.count()).select_from(TripPlanModel)
        if city:
            stmt = stmt.where(TripPlanModel.city == city)
        result = await self.session.execute(stmt)
        return result.scalar() or 0

    # ---- 删除 ----

    async def delete_plan(self, plan_id: str) -> bool:
        """删除计划（级联删除关联的 request）"""
        plan = await self.get_plan(plan_id)
        if not plan:
            return False

        # 删除关联的 request
        await self.session.execute(
            delete(TripRequestModel).where(TripRequestModel.id == plan.request_id)
        )
        # 删除 plan 本身
        await self.session.execute(
            delete(TripPlanModel).where(TripPlanModel.id == plan_id)
        )
        await self.session.flush()
        return True
