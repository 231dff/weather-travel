"""熔断器（Circuit Breaker）— Harness「纠正」层

对应《AI Agents 深入解析》1.2 节：连续失败时自动「断电」停止重试，
避免整个系统被反复失败的 Agent 拖垮（尤其是 LLM / MCP 的限流与计费）。

三态模型：
    closed  → 正常放行，统计失败
    open    → 连续失败达到阈值后「跳闸」，直接快速失败，不再重试
    half_open → 冷却期后放行一次试探请求，成功则闭合，失败则重新打开
"""

from __future__ import annotations

import time
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from loguru import logger


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitSnapshot:
    """熔断器状态快照（用于指标 / 健康检查）"""

    name: str
    state: str
    failure_count: int
    failure_threshold: int
    open_until: Optional[float]


class CircuitOpenError(RuntimeError):
    """熔断器已打开 —— 不携带底层异常细节，避免向上层泄露敏感信息"""

    def __init__(self, name: str, reason: str = "连续失败"):
        super().__init__(f"熔断器已打开: {name} ({reason})")
        self.name = name
        self.reason = reason


class CircuitBreaker:
    """线程安全的熔断器。

    以「名称」为单位管理多个受保护资源（如 attraction_agent / amap_mcp），
    每个名称共享一个熔断器实例，失败计数与状态在实例内聚合。
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 60.0,
    ):
        self.failure_threshold = max(1, failure_threshold)
        self.recovery_timeout = max(0.0, recovery_timeout)

        self._lock = threading.Lock()
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}
        self._half_open_probe: set[str] = set()

    def _now(self) -> float:
        return time.monotonic()

    # ---- 状态判定 ----

    def get_state(self, name: str) -> CircuitState:
        if name in self._opened_at:
            return CircuitState.OPEN
        if name in self._half_open_probe:
            return CircuitState.HALF_OPEN
        return CircuitState.CLOSED

    def allow(self, name: str) -> bool:
        """请求是否被放行（进入业务执行）。"""
        with self._lock:
            state = self.get_state(name)
            if state == CircuitState.CLOSED:
                return True

            if state == CircuitState.OPEN:
                opened_at = self._opened_at[name]
                if self._now() - opened_at >= self.recovery_timeout:
                    # 冷却期结束：进入半开，放行一次试探
                    del self._opened_at[name]
                    self._half_open_probe.add(name)
                    logger.info(f"熔断器 {name} 进入 half_open，放行一次试探")
                    return True
                return False

            # HALF_OPEN：仅放行一次（试探期间其他请求仍被拒绝）
            if name in self._half_open_probe:
                self._half_open_probe.discard(name)
                return True
            return False

    # ---- 结果反馈 ----

    def record_success(self, name: str) -> None:
        """业务执行成功：闭合熔断器并清零失败计数。"""
        with self._lock:
            self._half_open_probe.discard(name)
            self._failures[name] = 0
            if name in self._opened_at:
                del self._opened_at[name]
                logger.info(f"熔断器 {name} 试探成功，重新闭合")

    def record_failure(self, name: str) -> None:
        """业务执行失败：累加计数，达到阈值则打开。"""
        with self._lock:
            if name in self._half_open_probe:
                # 半开试探失败：立即重新打开
                self._half_open_probe.discard(name)
                self._opened_at[name] = self._now()
                self._failures[name] = self.failure_threshold
                logger.warning(f"熔断器 {name} 试探失败，重新打开")
                return

            self._failures[name] = self._failures.get(name, 0) + 1
            if self._failures[name] >= self.failure_threshold:
                self._opened_at[name] = self._now()
                logger.error(
                    f"熔断器 {name} 打开（连续失败 {self._failures[name]} 次），"
                    f"冷却 {self.recovery_timeout}s"
                )
                self._notify_open(name)

    def _notify_open(self, name: str) -> None:
        """熔断器打开时上报指标（懒加载避免模块循环依赖）。"""
        try:
            from .metrics import record_circuit_open
            record_circuit_open(name)
        except Exception:
            pass

    # ---- 查询 / 维护 ----

    def snapshot(self, name: str) -> CircuitSnapshot:
        with self._lock:
            state = self.get_state(name)
            return CircuitSnapshot(
                name=name,
                state=state.value,
                failure_count=self._failures.get(name, 0),
                failure_threshold=self.failure_threshold,
                open_until=(
                    self._opened_at[name] + self.recovery_timeout
                    if name in self._opened_at
                    else None
                ),
            )

    def reset(self, name: Optional[str] = None) -> None:
        """重置熔断器（测试或手动恢复用）。"""
        with self._lock:
            if name is None:
                self._failures.clear()
                self._opened_at.clear()
                self._half_open_probe.clear()
            else:
                self._failures.pop(name, None)
                self._opened_at.pop(name, None)
                self._half_open_probe.discard(name)
