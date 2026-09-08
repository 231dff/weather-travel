"""数据库引擎 & session 管理"""

from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from ..config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy 声明式基类"""
    pass


# 引擎和 session 工厂（惰性初始化）
_engine = None
_session_factory: "Optional[async_sessionmaker[AsyncSession]]" = None


def _get_database_url() -> str:
    """根据环境构建数据库连接 URL"""
    settings = get_settings()
    if settings.database_url:
        return settings.database_url

    if settings.environment == "production":
        return "postgresql+asyncpg://postgres:postgres@localhost:5432/trip_planner"
    else:
        # 开发/测试：SQLite
        import os
        db_path = os.path.join(os.getcwd(), "data", "trip_planner.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        return f"sqlite+aiosqlite:///{db_path}"


def get_engine():
    """获取数据库引擎（单例）"""
    global _engine
    if _engine is None:
        url = _get_database_url()
        _engine = create_async_engine(
            url,
            echo=False,
            pool_size=5,
            max_overflow=10,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """获取 session 工厂"""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def get_db() -> AsyncSession:
    """FastAPI 依赖注入：获取数据库 session"""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """初始化数据库表（开发用，生产用 Alembic 迁移）"""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """关闭数据库连接"""
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
