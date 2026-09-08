"""配置管理模块"""

import os
from pathlib import Path
from typing import List, Literal
from pydantic_settings import BaseSettings, SettingsConfigDict

# 显式加载 .env（原实现依赖旧框架内部的 load_dotenv；
# 现在 AutoGen 直接读环境变量，需在此兜底加载一次）
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    """应用配置 — 所有配置项通过环境变量或 .env 文件设置"""

    # ========== 应用基本配置 ==========
    app_name: str = "智能旅行助手"
    app_version: str = "1.0.0"
    debug: bool = False
    environment: Literal["dev", "staging", "production"] = "dev"

    # ========== 服务器配置 ==========
    host: str = "0.0.0.0"
    port: int = 8000

    # ========== CORS 配置 ==========
    cors_origins: str = (
        "http://localhost:5173,http://localhost:3000,"
        "http://127.0.0.1:5173,http://127.0.0.1:3000,"
        "http://localhost:80,http://localhost,"
        "http://127.0.0.1:80,http://127.0.0.1"
    )

    # ========== 高德地图 API 配置 ==========
    amap_api_key: str = ""

    # ========== Unsplash API 配置 ==========
    unsplash_access_key: str = ""
    unsplash_secret_key: str = ""

    # ========== LLM 配置 (由 AutoGen 从环境变量读取) ==========
    # LLM_API_KEY / LLM_BASE_URL / LLM_MODEL_ID
    # 保留兼容旧字段
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4"
    llm_timeout: int = 60

    # ========== AutoGen 编排配置 ==========
    autogen_termination_keyword: str = "TERMINATE"  # AutoGen 对话终止关键字
    autogen_max_turns: int = 3                       # 每个 agent.initiate_chat 的最大往返轮数（查询→工具→结果→作答 共 3 轮即可）

    # ========== 日志配置 ==========
    log_level: str = "INFO"
    log_format: Literal["dev", "json"] = "dev"
    log_dir: str = "logs"
    log_rotation: str = "10 MB"
    log_retention: str = "7 days"

    # ========== Agent 配置 ==========
    agent_timeout_seconds: int = 60
    agent_max_retries: int = 1
    agent_max_tool_iterations: int = 4
    agent_max_concurrency: int = 2  # 并发 LLM 调用上限，防止个人 key 触发 QPS 限流（429）
    # 规划步骤（planning）需要生成多天完整 JSON，比工具型步骤慢得多，
    # 单独给更长超时，避免因统一 60s 超时而降级为备用计划。
    planning_timeout_seconds: int = 180

    # ========== Harness 纠正层（熔断器） ==========
    circuit_failure_threshold: int = 5       # 连续失败 N 次后跳闸
    circuit_recovery_timeout_seconds: float = 60.0  # 冷却时长（秒）

    # ========== 轨迹持久化 ==========
    trajectory_dir: str = "data/trajectories"  # 每次运行的 JSONL 轨迹目录

    # ========== 数据库配置 ==========
    database_url: str = ""  # 留空则自动选择 SQLite(dev) / PostgreSQL(prod)
    data_dir: Path = Path("data")

    # ========== 缓存配置 ==========
    redis_url: str = ""  # 留空则使用内存缓存

    # ========== 安全配置 ==========
    api_keys: List[str] = []  # 有效的 API Key 列表，空列表 = 开发模式（不鉴权）

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    def get_cors_origins_list(self) -> List[str]:
        """获取 CORS origins 列表"""
        return [origin.strip() for origin in self.cors_origins.split(",")]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    # ---- AutoGen LLM 配置 ----

    def _llm_env(self) -> tuple[str, str, str]:
        """解析 LLM 配置：优先 LLM_* 环境变量，回退旧 OPENAI_* 字段。"""
        api_key = os.getenv("LLM_API_KEY") or self.openai_api_key
        base_url = os.getenv("LLM_BASE_URL") or self.openai_base_url
        model = os.getenv("LLM_MODEL_ID") or self.openai_model
        return api_key, base_url, model

    def get_autogen_llm_config(self) -> dict:
        """构造 AutoGen 的 llm_config（OpenAI 兼容协议，支持阿里通义/qwen）。"""
        api_key, base_url, model = self._llm_env()
        config: dict = {
            "model": model,
            "api_key": api_key,
            "base_url": base_url,
            "timeout": self.llm_timeout,
            "cache_seed": None,  # 关闭确定性缓存，避免每次返回相同计划
        }
        return config

    def get_openai_client_config(self) -> dict:
        """构造 AutoGen v0.2 的 OpenAI client config（用于 api_type/version 控制）。

        qwen 走 OpenAI 兼容协议，无需额外 api_type；这里作为显式扩展点保留。
        """
        _, _, model = self._llm_env()
        return {"model": model}


# ---- 全局配置实例 (惰性初始化) ----
_settings: "Optional[Settings]" = None


def get_settings() -> Settings:
    """获取配置实例（单例）"""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """强制重新加载配置"""
    global _settings
    _settings = Settings()
    return _settings


# ---- 配置校验 ----
def validate_config() -> None:
    """启动时校验必要的配置项"""
    settings = get_settings()
    errors: list[str] = []
    warnings: list[str] = []

    if not settings.amap_api_key:
        errors.append("AMAP_API_KEY 未配置 — 地图服务不可用")

    llm_api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not llm_api_key:
        warnings.append("LLM_API_KEY 或 OPENAI_API_KEY 未配置，LLM 功能可能无法使用")

    if settings.is_production and not settings.unsplash_access_key:
        warnings.append("生产环境下 Unsplash Access Key 未配置")

    if errors:
        raise ValueError("配置错误:\n" + "\n".join(f"  · {e}" for e in errors))

    if warnings:
        from loguru import logger
        for w in warnings:
            logger.warning(w)


# ---- 配置快照（用于启动日志，隐藏敏感信息） ----
def config_snapshot() -> dict:
    """返回去敏后的配置摘要"""
    settings = get_settings()
    llm_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    llm_url = os.getenv("LLM_BASE_URL") or settings.openai_base_url
    llm_model = os.getenv("LLM_MODEL_ID") or settings.openai_model

    return {
        "app": f"{settings.app_name} v{settings.app_version}",
        "environment": settings.environment,
        "server": f"{settings.host}:{settings.port}",
        "debug": settings.debug,
        "amap_key_configured": bool(settings.amap_api_key),
        "unsplash_key_configured": bool(settings.unsplash_access_key),
        "llm_key_configured": bool(llm_key),
        "llm_base_url": llm_url,
        "llm_model": llm_model,
        "log_level": settings.log_level,
        "log_format": settings.log_format,
    }
