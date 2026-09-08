"""多智能体旅行规划系统 — AutoGen 生产版

基于《AI Agents 深入解析》的 Harness 工程原则重构：
    Agent = LLM + 上下文 + 工具 + [约束 + 验证 + 纠正]

    - 上下文：流程驱动的系统提示词 + 结构化交接（list[dict] 而非裸文本）
    - 工具：AutoGen register_function 注册原生函数（search_poi_tool / get_weather_tool），
            消除正则解析与提示注入面
    - 约束：输入侧护栏（长度/控制字符）+ 输出侧 PII 脱敏
    - 验证：输出结构化校验（天数/预算/三餐/坐标），LLM 文本不被信任
    - 纠正：熔断器（连续失败「断电」）+ 指数退避重试 + 每步独立降级

结构：3 个 AssistantAgent（景点→天气→酒店）+ 1 个规划 Agent，
     通过 UserProxyAgent 执行工具、initiate_chats 确定性地顺序编排。
"""

from __future__ import annotations

import json
import asyncio
from datetime import datetime, timedelta
from typing import AsyncGenerator, Optional

from loguru import logger
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)
from autogen import AssistantAgent, UserProxyAgent, register_function

from ..services.llm_service import get_llm_config
from ..services.amap_service import search_poi_tool, get_weather_tool
from ..core.json_repair import extract_json, safe_json_loads
from ..core.circuit_breaker import CircuitBreaker, CircuitOpenError
from ..core.guardrails import redact_pii_in_plan
from ..core.trajectory import TrajectoryRecorder, build_status_bar
from ..core.validation import validate_plan
from ..core.metrics import record_agent_call, record_validation
from ..core.handoff import parse_list_response
from ..models.schemas import TripRequest, TripPlan, DayPlan, Meal
from ..config import get_settings


# ============ Agent 提示词（流程驱动，无正则工具标记） ============

ATTRACTION_AGENT_PROMPT = """你是景点搜索专家，负责根据城市与用户偏好搜索真实景点。

标准操作流程：
1. 调用工具 `search_poi_tool` 搜索景点（keywords=用户偏好, city=城市）。
2. 若结果为空，换一个更宽泛的关键词再搜一次。
3. 从返回结果中挑选 8~12 个最相关景点，整理成 JSON 数组输出。

必须遵守：
- 绝不编造工具未返回的景点名称、地址或坐标。
- 只能使用函数调用（function calling）访问工具，不要输出任何工具调用标记。
- 最终只输出一个 JSON 数组，格式如下（不要输出其他文字，完成后回复 TERMINATE）：

[
  {"name": "景点名", "address": "地址", "category": "类别",
   "location": {"longitude": 116.397, "latitude": 39.916}}
]
"""

WEATHER_AGENT_PROMPT = """你是天气查询专家，负责查询指定城市的天气预报。

标准操作流程：
1. 调用工具 `get_weather_tool` 查询城市天气。
2. 将结果整理为 JSON 数组输出。

必须遵守：
- 绝不编造天气数据，只能使用工具返回的结果。
- 只能通过函数调用访问工具。
- 最终只输出一个 JSON 数组，格式如下（完成后回复 TERMINATE）：

[
  {"date": "YYYY-MM-DD", "day_weather": "晴", "night_weather": "多云",
   "day_temp": 25, "night_temp": 15, "wind_direction": "南风", "wind_power": "1-3级"}
]
"""

HOTEL_AGENT_PROMPT = """你是酒店推荐专家，负责根据城市与住宿偏好推荐酒店。

标准操作流程：
1. 调用工具 `search_poi_tool` 搜索酒店（keywords=住宿偏好或"酒店", city=城市）。
2. 挑选 5~8 个合适酒店，整理成 JSON 数组输出。

必须遵守：
- 绝不编造酒店名称、地址或坐标。
- 只能通过函数调用访问工具。
- 最终只输出一个 JSON 数组，格式如下（完成后回复 TERMINATE）：

[
  {"name": "酒店名", "address": "地址", "type": "经济型酒店",
   "location": {"longitude": 116.397, "latitude": 39.916}}
]
"""

PLANNER_AGENT_PROMPT = """你是行程规划专家，负责把景点、天气、酒店信息整合为一份完整的旅行计划。

标准操作流程：
1. 阅读用户需求与上游 Agent 提供的结构化数据（景点/天气/酒店）。
2. 每天安排 2~3 个景点，并为每天推荐一个酒店、早中晚三餐。
3. 参考「运行状态栏」：上游某一步若标注 error/失败，说明该数据缺失，
   此时不要臆造缺失的数据，用已有信息尽力规划，并如实说明缺失项。
4. 输出一个完整的 JSON 旅行计划。

必须遵守：
- 景点的名称、地址、经纬度必须来自上游提供的景点数据，不得编造。
- 每天必须包含 breakfast/lunch/dinner 三餐。
- 温度必须是纯数字（不要带 °C 等单位）。
- 必须包含预算信息，且 total 必须等于四项分项之和。
- JSON 必须合法：不要尾部逗号、不要注释、key 必须用双引号。
- 只输出 JSON，不要输出任何解释文字，完成后回复 TERMINATE。

JSON 结构如下：
{
  "city": "城市",
  "start_date": "YYYY-MM-DD",
  "end_date": "YYYY-MM-DD",
  "days": [
    {
      "date": "YYYY-MM-DD", "day_index": 0, "description": "当日概述",
      "transportation": "交通方式", "accommodation": "住宿类型",
      "hotel": {"name": "酒店名", "address": "地址", "location": {"longitude": 0.0, "latitude": 0.0},
                "price_range": "300-500元", "rating": "4.5", "distance": "距景点2公里",
                "type": "经济型酒店", "estimated_cost": 400},
      "attractions": [
        {"name": "景点名", "address": "地址", "location": {"longitude": 0.0, "latitude": 0.0},
         "visit_duration": 120, "description": "描述", "category": "类别", "ticket_price": 60}
      ],
      "meals": [
        {"type": "breakfast", "name": "早餐", "description": "", "estimated_cost": 30},
        {"type": "lunch", "name": "午餐", "description": "", "estimated_cost": 50},
        {"type": "dinner", "name": "晚餐", "description": "", "estimated_cost": 80}
      ]
    }
  ],
  "weather_info": [
    {"date": "YYYY-MM-DD", "day_weather": "晴", "night_weather": "多云",
     "day_temp": 25, "night_temp": 15, "wind_direction": "南风", "wind_power": "1-3级"}
  ],
  "overall_suggestions": "总体建议",
  "budget": {"total_attractions": 180, "total_hotels": 1200, "total_meals": 480,
             "total_transportation": 200, "total": 2060}
}
"""


# ============ SSE 事件类型 ============

def _json_default(obj):
    """json.dumps 的 default 钩子：序列化 Pydantic 模型等非原生类型。

    done 事件的 detail 会携带 TripPlan（Pydantic 模型），
    而 json.dumps 默认无法处理，需在此转换为可序列化对象。
    """
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    # datetime 等兜底
    try:
        return str(obj)
    except Exception:
        raise TypeError(f"无法序列化对象: {type(obj).__name__}")


class StepEvent:
    """SSE 进度事件"""

    def __init__(self, step: str, status: str, message: str = "", detail: dict | None = None):
        self.step = step
        self.status = status  # "running" | "completed" | "error"
        self.message = message
        self.detail = detail or {}

    def to_sse(self) -> str:
        # detail 可能携带 Pydantic 模型（如 done 事件的 {"plan": TripPlan}），
        # json.dumps 无法直接序列化，这里统一用 default= 兜底转换。
        payload = json.dumps({
            "step": self.step,
            "status": self.status,
            "message": self.message,
            "detail": self.detail,
        }, ensure_ascii=False, default=_json_default)
        return f"data: {payload}\n\n"


# ============ 可重试的 Agent 错误 ============

class AgentTemporaryError(Exception):
    """临时错误，适合重试（如 LLM 限流 / 空结果）"""
    pass


# ============ AutoGen 编排辅助 ============

def _is_termination_msg(message: dict) -> bool:
    """判断消息是否应终止。

    关键：工具调用消息（content 为 None/空，但携带 tool_calls）不是终止消息，
    必须放行让 executor 去执行工具。仅当 content 是非空文本且包含终止关键字时终止。
    """
    if not isinstance(message, dict):
        return False
    content = message.get("content")
    if not content:
        return False
    if not isinstance(content, str):
        return False
    keyword = get_settings().autogen_termination_keyword
    return keyword in content


def _build_user_proxy() -> UserProxyAgent:
    """构造执行高德工具的 UserProxyAgent（executor）。

    工具的实际执行由 UserProxy 完成，AssistantAgent 只负责「提议」函数调用。
    """
    return UserProxyAgent(
        name="tool_executor",
        human_input_mode="NEVER",
        code_execution_config=False,
        max_consecutive_auto_reply=10,  # 允许连续执行工具并返回结果，勿设 0（会立即终止）
        is_termination_msg=_is_termination_msg,
        default_auto_reply="工具已执行。",
    )


def _register_tools(assistant: AssistantAgent, user_proxy: UserProxyAgent) -> None:
    """把纯 Python 工具函数注册为 Agent 可调用的能力。

    AutoGen 约定：caller = 提议工具调用的 LLM Agent，executor = 执行工具的用户代理。
    """
    register_function(
        search_poi_tool,
        caller=assistant,
        executor=user_proxy,
        name="search_poi_tool",
        description="搜索城市内 POI（景点/酒店等）。参数: keywords(关键词), city(城市), offset(条数)。返回 JSON 数组字符串。",
    )
    register_function(
        get_weather_tool,
        caller=assistant,
        executor=user_proxy,
        name="get_weather_tool",
        description="查询城市天气预报。参数: city(城市)。返回 JSON 数组字符串。",
    )


def _build_agent(
    name: str,
    system_prompt: str,
    llm_config: dict,
    tools: bool,
    user_proxy: Optional[UserProxyAgent],
) -> AssistantAgent:
    """构造一个 AssistantAgent；tools=True 时注册工具执行能力。"""
    agent = AssistantAgent(
        name=name,
        system_message=system_prompt,
        llm_config=llm_config,
        is_termination_msg=_is_termination_msg,
        max_consecutive_auto_reply=1,
    )
    if tools:
        _register_tools(agent, user_proxy)
    return agent


def _build_tool_agent(
    name: str,
    system_prompt: str,
    llm_config: dict,
) -> tuple[AssistantAgent, UserProxyAgent]:
    """构造一个带专属 executor 的工具 Agent（并行安全）。

    并行运行时若共享同一个 UserProxyAgent，多个 AssistantAgent 的
    工具调用会在其对话状态上互相交错；因此每个工具 Agent 各配一个
    独立 executor，规避竞态。
    """
    proxy = _build_user_proxy()
    agent = _build_agent(name, system_prompt, llm_config, tools=True, user_proxy=proxy)
    return agent, proxy


def _get_concurrency_semaphore() -> asyncio.Semaphore:
    """获取并发 LLM 调用上限的 Semaphore（单例）。

    并发阈值来自配置 agent_max_concurrency；实例一旦创建便固定上限，
    避免每次运行都新建 Semaphore 导致实际并发不受控。
    """
    global _concurrency_semaphore
    if _concurrency_semaphore is None:
        limit = max(1, int(getattr(get_settings(), "agent_max_concurrency", 2)))
        _concurrency_semaphore = asyncio.Semaphore(limit)
    return _concurrency_semaphore


def _run_autogen_step(
    assistant: AssistantAgent,
    user_proxy: Optional[UserProxyAgent],
    query: str,
    max_turns: int,
) -> str:
    """以 UserProxy → Assistant 的固定顺序发起一次对话，返回最终文本。

    AutoGen 的 initiate_chat 是同步阻塞的，由上层放到线程池执行；
    本函数只做编排，不关心异步/超时（超时在上层 _run_with_retry 用 asyncio.wait_for 控制）。
    """
    result = user_proxy.initiate_chat(
        recipient=assistant,
        message=query,
        max_turns=max_turns,
        silent=True,
    )
    last = _last_text(result)
    return last


def _last_text(chat_result) -> str:
    """从 ChatResult 中提取最后一条文本（优先 Assistant 的最终回复）。"""
    history = getattr(chat_result, "chat_history", None) or []
    for msg in reversed(history):
        if not isinstance(msg, dict):
            continue
        role = msg.get("role", "")
        content = msg.get("content")
        # 跳过工具调用 / 工具结果等非最终回答
        if isinstance(content, str) and content.strip() and role not in ("tool", "function"):
            return content.strip()
    # 兜底：summary 或最后一条内容
    summary = getattr(chat_result, "summary", None)
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    return ""


# ============ 主类 ============

class MultiAgentTripPlanner:
    """多智能体旅行规划系统（AutoGen 版）"""

    def __init__(self):
        logger.info("开始初始化多智能体旅行规划系统（AutoGen）...")

        try:
            settings = get_settings()
            self.timeout = settings.agent_timeout_seconds
            self.max_retries = settings.agent_max_retries
            self.max_turns = settings.autogen_max_turns
            self.trajectory_dir = getattr(settings, "trajectory_dir", "data/trajectories")

            # AutoGen llm_config（OpenAI 兼容协议，支持 qwen/通义）
            self.llm_config = get_llm_config()

            # 每个工具 Agent 各配一个独立 executor（并行安全）：
            # AutoGen 的 ConversableAgent 非线程安全，若多个 AssistantAgent 共享
            # 同一个 UserProxyAgent 并发 initiate_chat，工具调用会在其对话状态上
            # 互相交错；故不再共享，而是每个工具 Agent 独立一份 executor。
            self.attraction_agent, self.attraction_proxy = _build_tool_agent(
                "景点搜索专家", ATTRACTION_AGENT_PROMPT, self.llm_config,
            )
            self.weather_agent, self.weather_proxy = _build_tool_agent(
                "天气查询专家", WEATHER_AGENT_PROMPT, self.llm_config,
            )
            self.hotel_agent, self.hotel_proxy = _build_tool_agent(
                "酒店推荐专家", HOTEL_AGENT_PROMPT, self.llm_config,
            )
            # 规划 Agent 纯推理、无工具，单独一个 executor 用于发起对话
            self.planner_agent = _build_agent(
                "行程规划专家", PLANNER_AGENT_PROMPT, self.llm_config, tools=False,
                user_proxy=None,
            )
            self.planner_proxy = _build_user_proxy()

            # step_name -> executor 映射（供 _run_with_retry 按步查表）
            self._proxies = {
                "attractions": self.attraction_proxy,
                "weather": self.weather_proxy,
                "hotels": self.hotel_proxy,
                "planning": self.planner_proxy,
            }

            logger.info("多智能体系统初始化完成（AutoGen AssistantAgent x4）")

        except Exception:
            logger.exception("多智能体系统初始化失败")
            raise

    # ---- 公开 API ----

    async def plan_trip(self, request: TripRequest) -> TripPlan:
        """生成旅行计划（非流式版本，向后兼容）"""
        result = None
        async for event in self.plan_trip_streaming(request):
            if event.step == "done":
                result = event.detail.get("plan")
            elif event.step == "error":
                raise RuntimeError(event.message)
        if result is None:
            return self._create_fallback_plan(request)
        return result

    async def plan_trip_streaming(self, request: TripRequest) -> AsyncGenerator[StepEvent, None]:
        """生成旅行计划（SSE 流式版本），每步独立降级。"""
        log_ctx = logger.bind(city=request.city, days=request.travel_days)
        recorder = TrajectoryRecorder(self.trajectory_dir)
        steps: dict[str, str] = {}  # step -> status（用于状态栏）

        try:
            log_ctx.info("开始多智能体协作规划旅行", run_id=recorder.run_id)

            # ---- 步骤 1~3: 并行搜索景点 / 天气 / 酒店 ----
            # 三者彼此无依赖，并发执行可把这一段从 3×单步耗时压到 ≈1×单步耗时。
            # 各自用独立 executor（见 __init__），因此并发是安全的。
            yield StepEvent("attractions", "running", f"正在搜索{request.city}的景点...")
            yield StepEvent("weather", "running", f"正在查询{request.city}的天气...")
            yield StepEvent("hotels", "running", "正在搜索酒店...")
            for s in ("attractions", "weather", "hotels"):
                recorder.record(s, "running", f"执行 {s} 步骤")

            async def _run(name: str, agent: AssistantAgent, query: str) -> str:
                return await self._safe_run_step(recorder, name, agent, query)

            attractions, weather, hotels = await asyncio.gather(
                _run("attractions", self.attraction_agent, self._build_attraction_query(request)),
                _run("weather", self.weather_agent, f"请查询{request.city}的天气信息"),
                _run("hotels", self.hotel_agent, f"请搜索{request.city}的{request.accommodation}酒店"),
            )

            steps["attractions"] = "completed" if attractions else "error"
            yield StepEvent("attractions", "completed" if attractions else "error",
                            f"景点搜索{'完成' if attractions else '失败'}",
                            {"count": len(parse_list_response(attractions))})

            steps["weather"] = "completed" if weather else "error"
            yield StepEvent("weather", "completed" if weather else "error",
                            f"天气查询{'完成' if weather else '失败'}",
                            {"count": len(parse_list_response(weather))})

            steps["hotels"] = "completed" if hotels else "error"
            yield StepEvent("hotels", "completed" if hotels else "error",
                            f"酒店搜索{'完成' if hotels else '失败'}",
                            {"count": len(parse_list_response(hotels))})

            # ---- 步骤 4: 综合规划 ----
            yield StepEvent("planning", "running", "正在生成行程计划...")
            recorder.record("planning", "running", "整合信息生成计划")
            planner_query = self._build_planner_query(request, attractions, weather, hotels, steps)
            planner_response = await self._safe_run_step(
                recorder, "planning", self.planner_agent, planner_query,
            )
            steps["planning"] = "completed" if planner_response else "error"

            trip_plan = self._parse_and_validate(planner_response, request, recorder)
            if trip_plan is None:
                # 规划失败 → 后备计划
                trip_plan = self._create_fallback_plan(request)
                steps["planning"] = "error"
                yield StepEvent("planning", "error", "计划生成失败，使用备用方案")
            else:
                yield StepEvent("planning", "completed", "行程计划生成完成")

            recorder.record("done", "completed", "计划已就绪",
                            city=request.city, days=request.travel_days,
                            budget=trip_plan.budget.total if trip_plan.budget else None)
            log_ctx.info("旅行计划生成成功", run_id=recorder.run_id)
            yield StepEvent("done", "completed", "旅行计划已就绪", {"plan": trip_plan})

        except Exception as e:
            log_ctx.exception("旅行计划生成失败")
            recorder.record("error", "error", str(e))
            yield StepEvent("error", "error", str(e))
            fallback = self._create_fallback_plan(request)
            yield StepEvent("done", "completed", "使用备用方案", {"plan": fallback})

    # ---- 每步独立执行（降级 + 熔断 + 重试） ----

    async def _safe_run_step(
        self, recorder: TrajectoryRecorder, step_name: str,
        agent: AssistantAgent, query: str,
    ) -> str:
        """执行单个 Agent 步骤：熔断器门控 + 重试 + 失败降级。

        单步失败不会拖垮整个流水线，而是返回空字符串让下游以「降级」方式继续。
        """
        breaker = get_circuit_breaker()
        try:
            # 并发限流：所有 LLM 步骤（含重试）都受 agent_max_concurrency 约束。
            # 并行执行的三个搜索步骤会争抢同一把信号量，超额者在此排队等待，
            # 避免瞬时并发打满 LLM 供应商的 QPS 配额（429）。
            async with _get_concurrency_semaphore():
                result = await self._run_with_retry(agent, query, step_name)
            breaker.record_success(step_name)
            record_agent_call(True)
            recorder.record(step_name, "completed", f"{step_name} 完成")
            return result
        except CircuitOpenError:
            logger.warning(f"{step_name} 因熔断器打开被跳过")
            record_agent_call(False)
            recorder.record(step_name, "skipped", "熔断器打开，跳过")
            return ""
        except AgentTemporaryError as e:
            logger.error(f"{step_name} 重试后仍失败: {e}")
            breaker.record_failure(step_name)
            record_agent_call(False)
            recorder.record(step_name, "error", str(e))
            return ""
        except Exception as e:
            logger.exception(f"{step_name} 未预期异常")
            breaker.record_failure(step_name)
            record_agent_call(False)
            recorder.record(step_name, "error", str(e))
            return ""

    async def _run_with_retry(self, agent: AssistantAgent, query: str, step_name: str) -> str:
        """在线程池中运行 Agent，带指数退避重试（由熔断器门控）。"""
        settings = get_settings()
        breaker = get_circuit_breaker()

        # 熔断器门控：打开时快速失败，不进入重试
        if not breaker.allow(step_name):
            raise CircuitOpenError(step_name)

        @retry(
            stop=stop_after_attempt(settings.agent_max_retries + 1),
            wait=wait_exponential(multiplier=1, min=2, max=30),
            retry=retry_if_exception_type((AgentTemporaryError, asyncio.TimeoutError)),
            before_sleep=before_sleep_log(logger, "WARNING"),
            reraise=True,
        )
        async def _run_once() -> str:
            try:
                loop = asyncio.get_running_loop()
                # 按步选择独立 executor，避免并行时共享 UserProxy 引发状态交错
                proxy = self._proxies[step_name]
                # planning 步骤生成多天完整 JSON，单独用更长超时
                timeout = (
                    settings.planning_timeout_seconds
                    if step_name == "planning"
                    else settings.agent_timeout_seconds
                )
                result = await asyncio.wait_for(
                    loop.run_in_executor(
                        None,
                        _run_autogen_step,
                        agent,
                        proxy,
                        query,
                        self.max_turns,
                    ),
                    timeout=timeout,
                )
                if not result or len(str(result).strip()) < 10:
                    raise AgentTemporaryError(f"{step_name} 返回空结果")
                return result
            except asyncio.TimeoutError:
                logger.warning(f"{step_name} 超时 ({timeout}s)，将重试...")
                raise

        return await _run_once()

    # ---- 查询构建 ----

    def _build_attraction_query(self, request: TripRequest) -> str:
        keywords = request.preferences[0] if request.preferences else "景点"
        extra = f" 额外要求: {request.free_text_input}" if request.free_text_input else ""
        return (
            f"请搜索{request.city}的{keywords}相关景点，并返回 JSON 数组。"
            f"{extra}"
        )

    def _build_planner_query(
        self,
        request: TripRequest,
        attractions: str,
        weather: str,
        hotels: str,
        steps: dict[str, str],
    ) -> str:
        # 结构化交接：把上游结果解析为 JSON 后序列化，而非直接拼裸文本
        attractions_data = parse_list_response(attractions)
        weather_data = parse_list_response(weather)
        hotels_data = parse_list_response(hotels)

        query = f"""请为 {request.city} 生成 {request.travel_days} 天旅行计划。

**基本信息:**
- 城市: {request.city}
- 日期: {request.start_date} 至 {request.end_date}
- 天数: {request.travel_days} 天
- 交通方式: {request.transportation}
- 住宿偏好: {request.accommodation}
- 旅行偏好: {', '.join(request.preferences) if request.preferences else '无'}
"""

        if request.free_text_input:
            query += f"- 额外要求: {request.free_text_input}\n"

        query += f"""
**景点数据（JSON）:**
{json.dumps(attractions_data, ensure_ascii=False) if attractions_data else "[]"}

**天气数据（JSON）:**
{json.dumps(weather_data, ensure_ascii=False) if weather_data else "[]"}

**酒店数据（JSON）:**
{json.dumps(hotels_data, ensure_ascii=False) if hotels_data else "[]"}

{build_status_bar([(k, v, "") for k, v in steps.items()])}

请严格按系统提示词中的 JSON 结构输出完整旅行计划。
"""
        return query

    # ---- 解析 + 验证 ----

    def _parse_and_validate(
        self, response: str, request: TripRequest, recorder: TrajectoryRecorder
    ) -> Optional[TripPlan]:
        """解析 LLM 输出 → 输出侧结构化验证 → PII 脱敏 → 构造 TripPlan。"""
        try:
            json_str = extract_json(response)
            data = safe_json_loads(json_str, repair=True)
            if not isinstance(data, dict):
                raise ValueError("LLM 输出不是 JSON 对象")

            # 输出侧护栏：PII 脱敏
            data = redact_pii_in_plan(data)

            # 输出侧验证：天数 / 预算 / 三餐 / 坐标（确定性规则，不信任 LLM 文本）
            report = validate_plan(data, request.travel_days)
            record_validation("failed" if report.errors else "passed",
                              repair_count=len(report.repaired))
            recorder.record(
                "validation",
                "completed" if report.ok else "warning",
                f"errors={len(report.errors)} warnings={len(report.warnings)}",
                repaired=report.repaired,
            )

            if report.errors:
                logger.warning(
                    "旅行计划输出验证发现问题，降级为后备计划",
                    errors=report.errors,
                )
                return None

            return TripPlan(**data)

        except Exception:
            logger.exception("JSON 解析 / 构造失败，使用备用方案")
            return None

    # ---- 备用方案 ----

    @staticmethod
    def _create_fallback_plan(request: TripRequest) -> TripPlan:
        """创建备用计划（Agent 完全失败时）"""
        logger.warning(f"为 {request.city} 生成备用计划（{request.travel_days} 天）")

        start_date = datetime.strptime(request.start_date, "%Y-%m-%d")
        days = []

        for i in range(request.travel_days):
            current_date = start_date + timedelta(days=i)
            day_plan = DayPlan(
                date=current_date.strftime("%Y-%m-%d"),
                day_index=i,
                description=f"第{i + 1}天: 服务暂时不可用，请根据偏好自由安排。",
                transportation=request.transportation,
                accommodation=request.accommodation,
                attractions=[],
                meals=[
                    Meal(type="breakfast", name="早餐", description="请自行安排"),
                    Meal(type="lunch", name="午餐", description="请自行安排"),
                    Meal(type="dinner", name="晚餐", description="请自行安排"),
                ],
            )
            days.append(day_plan)

        return TripPlan(
            city=request.city,
            start_date=request.start_date,
            end_date=request.end_date,
            days=days,
            weather_info=[],
            overall_suggestions=(
                f"很抱歉，{request.city}的{request.travel_days}日游行程自动规划暂时失败。"
                f"建议您手动搜索当地热门景点和餐厅，或稍后重试。"
            ),
            budget=None,
        )


# ---- 全局实例 ----

_multi_agent_planner: "Optional[MultiAgentTripPlanner]" = None
_circuit_breaker: "Optional[CircuitBreaker]" = None
_concurrency_semaphore: "Optional[asyncio.Semaphore]" = None


def get_circuit_breaker() -> CircuitBreaker:
    """获取熔断器单例（供编排层与健康检查复用）"""
    global _circuit_breaker
    if _circuit_breaker is None:
        settings = get_settings()
        _circuit_breaker = CircuitBreaker(
            failure_threshold=getattr(settings, "circuit_failure_threshold", 5),
            recovery_timeout=getattr(settings, "circuit_recovery_timeout_seconds", 60.0),
        )
    return _circuit_breaker


def get_trip_planner_agent() -> MultiAgentTripPlanner:
    """获取多智能体旅行规划系统实例（单例模式）"""
    global _multi_agent_planner
    if _multi_agent_planner is None:
        _multi_agent_planner = MultiAgentTripPlanner()
    return _multi_agent_planner


def reset_trip_planner_agent() -> None:
    """重置旅行规划 Agent 与熔断器（测试用）"""
    global _multi_agent_planner, _circuit_breaker, _concurrency_semaphore
    _multi_agent_planner = None
    _circuit_breaker = None
    _concurrency_semaphore = None
    logger.debug("旅行规划 Agent 与熔断器已重置")
