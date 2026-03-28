"""Error recovery — retry logic, circuit breaker, graceful degradation."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from datetime import datetime, timedelta
from enum import Enum

import structlog

log = structlog.get_logger()


class CircuitState(str, Enum):
    CLOSED = "closed"      # normal operation
    OPEN = "open"          # failing, reject requests
    HALF_OPEN = "half_open"  # testing recovery


class CircuitBreaker:
    """Circuit breaker for LLM provider calls.

    CLOSED → errors exceed threshold → OPEN (reject all)
    OPEN → after cooldown → HALF_OPEN (allow one test)
    HALF_OPEN → success → CLOSED / failure → OPEN
    """

    def __init__(self, failure_threshold: int = 5, cooldown_seconds: int = 60):
        self.state = CircuitState.CLOSED
        self.failure_threshold = failure_threshold
        self.cooldown = cooldown_seconds
        self._failures = 0
        self._last_failure: datetime | None = None
        self._last_success: datetime | None = None

    def can_execute(self) -> bool:
        if self.state == CircuitState.CLOSED:
            return True
        if self.state == CircuitState.OPEN:
            if self._last_failure and (datetime.utcnow() - self._last_failure).total_seconds() > self.cooldown:
                self.state = CircuitState.HALF_OPEN
                log.info("circuit_half_open")
                return True
            return False
        return True  # HALF_OPEN allows one attempt

    def record_success(self) -> None:
        self._failures = 0
        self._last_success = datetime.utcnow()
        if self.state != CircuitState.CLOSED:
            self.state = CircuitState.CLOSED
            log.info("circuit_closed")

    def record_failure(self) -> None:
        self._failures += 1
        self._last_failure = datetime.utcnow()
        if self._failures >= self.failure_threshold and self.state == CircuitState.CLOSED:
            self.state = CircuitState.OPEN
            log.warning("circuit_opened", failures=self._failures)
        elif self.state == CircuitState.HALF_OPEN:
            self.state = CircuitState.OPEN
            log.warning("circuit_reopened")

    def get_status(self) -> dict:
        return {
            "state": self.state.value,
            "failures": self._failures,
            "threshold": self.failure_threshold,
            "cooldown": self.cooldown,
        }


async def retry_with_backoff(
    func,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: tuple = (Exception,),
    circuit: CircuitBreaker | None = None,
):
    """Retry an async function with exponential backoff.

    Usage:
        result = await retry_with_backoff(
            lambda: provider.complete(model="...", messages=[...]),
            max_retries=3,
            circuit=my_circuit_breaker,
        )
    """
    last_error = None
    for attempt in range(max_retries + 1):
        if circuit and not circuit.can_execute():
            raise RuntimeError(f"Circuit breaker is {circuit.state.value}")
        try:
            result = await func()
            if circuit:
                circuit.record_success()
            return result
        except exceptions as e:
            last_error = e
            if circuit:
                circuit.record_failure()
            if attempt < max_retries:
                delay = min(base_delay * (2 ** attempt), max_delay)
                log.warning("retry", attempt=attempt + 1, max=max_retries, delay=delay, error=str(e)[:100])
                await asyncio.sleep(delay)
    raise last_error


class HealthTracker:
    """Tracks system health across all components."""

    def __init__(self):
        self._components: dict[str, dict] = {}
        self._error_log: deque[dict] = deque(maxlen=100)

    def register(self, name: str) -> None:
        self._components[name] = {
            "status": "healthy",
            "last_check": datetime.utcnow().isoformat(),
            "errors": 0,
            "uptime_start": datetime.utcnow().isoformat(),
        }

    def record_error(self, component: str, error: str) -> None:
        if component in self._components:
            self._components[component]["errors"] += 1
            self._components[component]["status"] = "degraded"
        self._error_log.append({
            "component": component,
            "error": error[:200],
            "timestamp": datetime.utcnow().isoformat(),
        })

    def record_healthy(self, component: str) -> None:
        if component in self._components:
            self._components[component]["status"] = "healthy"
            self._components[component]["last_check"] = datetime.utcnow().isoformat()

    def get_status(self) -> dict:
        overall = "healthy"
        for c in self._components.values():
            if c["status"] != "healthy":
                overall = "degraded"
                break
        return {
            "overall": overall,
            "components": dict(self._components),
            "recent_errors": list(self._error_log)[-10:],
        }
