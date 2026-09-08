"""熔断器单元测试（无外部框架依赖）"""

import time
from app.core.circuit_breaker import CircuitBreaker, CircuitOpenError, CircuitState


class TestCircuitBreaker:
    def test_starts_closed(self):
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60)
        assert cb.get_state("step1") == CircuitState.CLOSED

    def test_opens_after_threshold(self):
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60)
        for _ in range(2):
            cb.record_failure("step1")
        assert cb.get_state("step1") == CircuitState.CLOSED

        cb.record_failure("step1")
        assert cb.get_state("step1") == CircuitState.OPEN

    def test_open_blocks_and_raises(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=60)
        cb.record_failure("step1")
        cb.record_failure("step1")
        assert cb.allow("step1") is False

    def test_recovery_after_timeout(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=0.05)
        cb.record_failure("step1")
        cb.record_failure("step1")
        assert cb.get_state("step1") == CircuitState.OPEN

        time.sleep(0.08)
        # 冷却期结束 → half_open 放行一次试探
        assert cb.allow("step1") is True

    def test_success_closes(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=0.05)
        cb.record_failure("step1")
        cb.record_failure("step1")
        time.sleep(0.08)
        cb.allow("step1")  # 试探放行
        cb.record_success("step1")
        assert cb.get_state("step1") == CircuitState.CLOSED

    def test_half_open_failure_reopens(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=0.05)
        cb.record_failure("step1")
        cb.record_failure("step1")
        time.sleep(0.08)
        cb.allow("step1")  # 试探
        cb.record_failure("step1")  # 试探失败
        assert cb.get_state("step1") == CircuitState.OPEN

    def test_snapshot_fields(self):
        cb = CircuitBreaker(failure_threshold=3, recovery_timeout=60)
        cb.record_failure("step1")
        snap = cb.snapshot("step1")
        assert snap.name == "step1"
        assert snap.failure_count == 1
        assert snap.failure_threshold == 3

    def test_reset(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_timeout=60)
        cb.record_failure("step1")
        cb.record_failure("step1")
        assert cb.get_state("step1") == CircuitState.OPEN
        cb.reset("step1")
        assert cb.get_state("step1") == CircuitState.CLOSED
        assert cb.snapshot("step1").failure_count == 0
