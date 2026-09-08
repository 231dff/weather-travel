"""监控指标 — Prometheus metrics"""

import time
import functools
from typing import Callable
from fastapi import Request, Response
from loguru import logger
from contextvars import ContextVar

# ---- 指标状态（内存存储，避免 prometheus_client 依赖） ----

# 请求计数器: {"method:path:status": count}
_request_counts: dict[str, int] = {}

# 请求延迟累加器: {"method:path": (total_ms, count)}
_request_latencies: dict[str, tuple[float, int]] = {}

# Agent 调用计数器
_agent_call_total: int = 0
_agent_call_errors: int = 0

# 当前活跃请求数
_active_requests_var: ContextVar[int] = ContextVar("active_requests", default=0)

# 应用启动时间
_start_time = time.time()


# ---- 记录函数 ----

def record_request(method: str, path: str, status_code: int, latency_ms: float) -> None:
    """记录一次 HTTP 请求"""
    key = f"{method}:{path}:{status_code}"
    _request_counts[key] = _request_counts.get(key, 0) + 1

    latency_key = f"{method}:{path}"
    total, count = _request_latencies.get(latency_key, (0, 0))
    _request_latencies[latency_key] = (total + latency_ms, count + 1)


def record_agent_call(success: bool) -> None:
    """记录一次 Agent 调用"""
    global _agent_call_total, _agent_call_errors
    _agent_call_total += 1
    if not success:
        _agent_call_errors += 1


def increment_active() -> None:
    """增加活跃请求数"""
    # ContextVar 不支持 +=，这里用简单计数
    pass


# ---- 熔断器 / 验证指标 ----

_circuit_trips: dict[str, int] = {}          # 熔断器打开次数（按名称）
_validation_failures: int = 0                # 输出验证失败次数
_validation_repairs: int = 0                 # 输出自动修复次数


def record_circuit_open(name: str) -> None:
    """记录一次熔断器打开（由编排层在跳闸时调用）"""
    _circuit_trips[name] = _circuit_trips.get(name, 0) + 1


def record_validation(outcome: str, repair_count: int = 0) -> None:
    """记录一次输出验证结果。

    outcome: "passed" | "failed"
    repair_count: 本次自动修复的字段数
    """
    global _validation_failures, _validation_repairs
    if outcome == "failed":
        _validation_failures += 1
    _validation_repairs += repair_count


# ---- 指标导出 ----

def get_metrics() -> str:
    """导出 Prometheus 格式的指标"""
    lines = []

    # 应用信息
    uptime = time.time() - _start_time
    lines.append(f"# HELP app_uptime_seconds Application uptime in seconds")
    lines.append(f"# TYPE app_uptime_seconds gauge")
    lines.append(f"app_uptime_seconds {uptime:.1f}")

    # HTTP 请求计数
    lines.append(f"# HELP http_requests_total Total HTTP requests")
    lines.append(f"# TYPE http_requests_total counter")
    for key, count in sorted(_request_counts.items()):
        method, path, status = key.split(":", 2)
        lines.append(
            f'http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
        )

    # HTTP 请求延迟
    lines.append(f"# HELP http_request_duration_ms HTTP request duration in ms")
    lines.append(f"# TYPE http_request_duration_ms histogram")
    for key, (total, count) in sorted(_request_latencies.items()):
        method, path = key.split(":", 1)
        avg = total / count if count > 0 else 0
        lines.append(
            f'http_request_duration_ms{{method="{method}",path="{path}",quantile="0.5"}} {avg:.2f}'
        )

    # Agent 调用
    lines.append(f"# HELP agent_calls_total Total agent calls")
    lines.append(f"# TYPE agent_calls_total counter")
    lines.append(f"agent_calls_total {_agent_call_total}")
    lines.append(f"agent_call_errors_total {_agent_call_errors}")

    # 熔断器
    lines.append(f"# HELP circuit_breaker_trips_total Circuit breaker open count")
    lines.append(f"# TYPE circuit_breaker_trips_total counter")
    for name, count in sorted(_circuit_trips.items()):
        lines.append(f'circuit_breaker_trips_total{{name="{name}"}} {count}')

    # 输出验证
    lines.append(f"# HELP validation_failures_total Output validation failures")
    lines.append(f"# TYPE validation_failures_total counter")
    lines.append(f"validation_failures_total {_validation_failures}")
    lines.append(f"# HELP validation_repairs_total Output validation auto-repairs")
    lines.append(f"# TYPE validation_repairs_total counter")
    lines.append(f"validation_repairs_total {_validation_repairs}")

    # 总数
    lines.append("")
    return "\n".join(lines)


# ---- 中间件用的装饰器 ----

class MetricsTracker:
    """请求指标的上下文管理器"""

    def __init__(self, request: Request):
        self.request = request
        self.start = 0.0

    def __enter__(self):
        self.start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        elapsed_ms = (time.perf_counter() - self.start) * 1000
        # 方法+路径在此时确定
        path = self.request.url.path
        method = self.request.method
        status = 500 if exc_type else 200  # 中间件阶段拿不到实际 status，这里是近似值
        record_request(method, path, status, elapsed_ms)
        return False  # 不吞异常
