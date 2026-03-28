"""Tests for runtime systems — approval, rate limiting, circuit breaker, health."""

import asyncio

import pytest

from openguild.runtime.loop import ApprovalManager, RateLimiter
from openguild.runtime.recovery import CircuitBreaker, CircuitState, HealthTracker


# ── Circuit Breaker ──

class TestCircuitBreaker:
    def test_initial_closed(self):
        cb = CircuitBreaker(failure_threshold=3)
        assert cb.state == CircuitState.CLOSED
        assert cb.can_execute() is True

    def test_opens_after_threshold(self):
        cb = CircuitBreaker(failure_threshold=3)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CircuitState.CLOSED
        cb.record_failure()
        assert cb.state == CircuitState.OPEN
        assert cb.can_execute() is False

    def test_success_resets(self):
        cb = CircuitBreaker(failure_threshold=3)
        cb.record_failure()
        cb.record_failure()
        cb.record_success()
        assert cb._failures == 0
        assert cb.state == CircuitState.CLOSED

    def test_half_open_after_cooldown(self):
        cb = CircuitBreaker(failure_threshold=2, cooldown_seconds=0)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CircuitState.OPEN
        # With 0 cooldown, should transition immediately
        assert cb.can_execute() is True
        assert cb.state == CircuitState.HALF_OPEN

    def test_half_open_failure_reopens(self):
        cb = CircuitBreaker(failure_threshold=2, cooldown_seconds=0)
        cb.record_failure()
        cb.record_failure()
        cb.can_execute()  # transitions to HALF_OPEN
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_half_open_success_closes(self):
        cb = CircuitBreaker(failure_threshold=2, cooldown_seconds=0)
        cb.record_failure()
        cb.record_failure()
        cb.can_execute()  # HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitState.CLOSED

    def test_get_status(self):
        cb = CircuitBreaker(failure_threshold=5, cooldown_seconds=60)
        status = cb.get_status()
        assert status["state"] == "closed"
        assert status["failures"] == 0
        assert status["threshold"] == 5


# ── Approval Manager ──

class TestApprovalManager:
    @pytest.mark.asyncio
    async def test_request_and_resolve(self):
        am = ApprovalManager()
        await am.request("req1", "spike", "exec", "ls -la", "test context")
        pending = am.get_pending()
        assert len(pending) == 1
        assert pending[0]["tool"] == "exec"
        assert pending[0]["risk_level"] == "high"

        am.resolve("req1", True)
        assert len(am.get_pending()) == 0
        all_reqs = am.get_all()
        assert all_reqs[0]["status"] == "approved"

    @pytest.mark.asyncio
    async def test_deny(self):
        am = ApprovalManager()
        await am.request("req2", "faye", "browser", "https://darkweb.onion")
        am.resolve("req2", False)
        assert am.get_all()[0]["status"] == "denied"

    @pytest.mark.asyncio
    async def test_wait_for_decision_approved(self):
        am = ApprovalManager()
        await am.request("req3", "spike", "web_search", "test")

        async def resolve_later():
            await asyncio.sleep(0.1)
            am.resolve("req3", True)

        asyncio.create_task(resolve_later())
        result = await am.wait_for_decision("req3", timeout=2.0)
        assert result is True

    @pytest.mark.asyncio
    async def test_wait_for_decision_timeout(self):
        am = ApprovalManager()
        await am.request("req4", "spike", "exec", "rm -rf /")
        result = await am.wait_for_decision("req4", timeout=0.1)
        assert result is False
        assert am.get_all()[0]["status"] == "expired"

    @pytest.mark.asyncio
    async def test_risk_assessment(self):
        am = ApprovalManager()
        await am.request("r1", "a", "exec", "cmd")
        await am.request("r2", "a", "web_search", "query")
        all_reqs = am.get_all()
        risks = {r["id"]: r["risk_level"] for r in all_reqs}
        assert risks["r1"] == "high"
        assert risks["r2"] == "medium"


# ── Rate Limiter ──

class TestRateLimiter:
    def test_no_limit_allows(self):
        rl = RateLimiter()
        allowed, _ = rl.check("agent1")
        assert allowed is True

    def test_under_limit_allows(self):
        rl = RateLimiter()
        rl.set_agent_limit("agent1", 1000)
        rl.record("agent1", 500)
        allowed, _ = rl.check("agent1")
        assert allowed is True

    def test_over_limit_blocks(self):
        rl = RateLimiter()
        rl.set_agent_limit("agent1", 100)
        rl.record("agent1", 150)
        allowed, reason = rl.check("agent1")
        assert allowed is False
        assert "rate limit" in reason.lower()

    def test_guild_limit(self):
        rl = RateLimiter()
        rl.set_guild_limit("bebop", 200)
        rl.record("spike", 100, guild_ids=["bebop"])
        rl.record("jet", 150, guild_ids=["bebop"])
        allowed, reason = rl.check("ein", guild_ids=["bebop"])
        assert allowed is False
        assert "bebop" in reason.lower()

    def test_different_agents_independent(self):
        rl = RateLimiter()
        rl.set_agent_limit("agent1", 100)
        rl.set_agent_limit("agent2", 100)
        rl.record("agent1", 150)
        allowed1, _ = rl.check("agent1")
        allowed2, _ = rl.check("agent2")
        assert allowed1 is False
        assert allowed2 is True


# ── Health Tracker ──

class TestHealthTracker:
    def test_register_and_healthy(self):
        ht = HealthTracker()
        ht.register("redis")
        ht.register("postgres")
        status = ht.get_status()
        assert status["overall"] == "healthy"
        assert "redis" in status["components"]

    def test_degraded_on_error(self):
        ht = HealthTracker()
        ht.register("redis")
        ht.record_error("redis", "Connection refused")
        status = ht.get_status()
        assert status["overall"] == "degraded"
        assert status["components"]["redis"]["status"] == "degraded"
        assert status["components"]["redis"]["errors"] == 1

    def test_recovery(self):
        ht = HealthTracker()
        ht.register("redis")
        ht.record_error("redis", "timeout")
        ht.record_healthy("redis")
        assert ht.get_status()["components"]["redis"]["status"] == "healthy"

    def test_error_log(self):
        ht = HealthTracker()
        ht.register("api")
        ht.record_error("api", "500 error")
        ht.record_error("api", "timeout")
        status = ht.get_status()
        assert len(status["recent_errors"]) == 2
