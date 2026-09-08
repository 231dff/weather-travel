"""数据库模型"""

import uuid
from datetime import datetime
from sqlalchemy import String, Integer, Float, Text, DateTime, JSON, func, ForeignKey
from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional

from ..core.database import Base


def _generate_id() -> str:
    return uuid.uuid4().hex[:12]


class TripRequestModel(Base):
    """旅行请求记录"""
    __tablename__ = "trip_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_generate_id)
    city: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), nullable=False)
    travel_days: Mapped[int] = mapped_column(Integer, nullable=False)
    transportation: Mapped[str] = mapped_column(String(100), default="")
    accommodation: Mapped[str] = mapped_column(String(100), default="")
    preferences: Mapped[str] = mapped_column(Text, default="[]")  # JSON 字符串
    free_text_input: Mapped[Optional[str]] = mapped_column(Text, default="")
    client_ip: Mapped[Optional[str]] = mapped_column(String(45), default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # 关联的计划
    plan: Mapped[Optional["TripPlanModel"]] = relationship(
        back_populates="request", uselist=False, cascade="all, delete-orphan"
    )


class TripPlanModel(Base):
    """旅行计划记录"""
    __tablename__ = "trip_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_generate_id)
    request_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("trip_requests.id"), index=True, nullable=False
    )
    city: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), nullable=False)
    plan_data: Mapped[dict] = mapped_column(JSON, nullable=False)  # 完整的 TripPlan JSON
    overall_suggestions: Mapped[str] = mapped_column(Text, default="")
    budget_total: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    status: Mapped[str] = mapped_column(String(20), default="completed")  # completed / fallback / failed
    generation_time_ms: Mapped[Optional[int]] = mapped_column(Integer, default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # 关联的请求
    request: Mapped["TripRequestModel"] = relationship(
        back_populates="plan", foreign_keys=[request_id],
        primaryjoin="TripPlanModel.request_id == TripRequestModel.id",
    )
