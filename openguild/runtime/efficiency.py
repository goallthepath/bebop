"""Efficiency Monitor — Darwinian natural selection for agents.

Agents that don't deliver value for their cost get suspended.
efficiency = (output_value) / cost
Below threshold for N cycles → suspended.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta

import structlog

from openguild.config import settings

log = structlog.get_logger()


class EfficiencyMetric:
    """Single agent's efficiency tracking."""

    __slots__ = ("agent_id", "scores", "costs", "outputs", "suspended", "suspend_reason", "last_check")

    def __init__(self, agent_id: str):
        self.agent_id = agent_id
        self.scores: list[float] = []
        self.costs: list[float] = []
        self.outputs: list[float] = []
        self.suspended = False
        self.suspend_reason = ""
        self.last_check = datetime.utcnow()

    @property
    def current(self) -> float:
        window = self.scores[-settings.efficiency_window:]
        return sum(window) / len(window) if window else 1.0

    @property
    def total_cost(self) -> float:
        return sum(self.costs)

    @property
    def trend(self) -> str:
        if len(self.scores) < 3:
            return "insufficient_data"
        recent = self.scores[-3:]
        if recent[-1] > recent[0] * 1.1:
            return "improving"
        if recent[-1] < recent[0] * 0.9:
            return "declining"
        return "stable"


class EfficiencyMonitor:
    """Monitors all agents and suspends inefficient ones.

    The system uses a simple but powerful metric:
    efficiency = output_tokens / cost_usd

    This rewards agents that produce more output per dollar.
    An agent consistently below the threshold gets suspended.
    """

    def __init__(self, threshold: float | None = None, window: int | None = None):
        self.threshold = threshold or settings.efficiency_threshold
        self.window = window or settings.efficiency_window
        self._metrics: dict[str, EfficiencyMetric] = {}
        self._suspend_callbacks: list = []
        self._monitor_task: asyncio.Task | None = None

    def get_or_create(self, agent_id: str) -> EfficiencyMetric:
        if agent_id not in self._metrics:
            self._metrics[agent_id] = EfficiencyMetric(agent_id)
        return self._metrics[agent_id]

    def record(self, agent_id: str, cost: float, output_tokens: int, quality: float = 1.0) -> float:
        """Record an action and return current efficiency score."""
        m = self.get_or_create(agent_id)
        if cost > 0:
            raw_efficiency = (output_tokens * quality) / cost
            # Normalize to 0-1 range (10000 tokens/$1 = 1.0 efficiency)
            normalized = min(raw_efficiency / 10000, 2.0)
        else:
            normalized = 1.0

        m.scores.append(normalized)
        m.costs.append(cost)
        m.outputs.append(output_tokens)

        # Keep window manageable
        if len(m.scores) > 200:
            m.scores = m.scores[-200:]
            m.costs = m.costs[-200:]
            m.outputs = m.outputs[-200:]

        return m.current

    def should_suspend(self, agent_id: str) -> tuple[bool, str]:
        """Check if an agent should be suspended."""
        m = self.get_or_create(agent_id)
        if len(m.scores) < self.window:
            return False, "insufficient_data"

        if m.current < self.threshold:
            reason = f"efficiency {m.current:.3f} < threshold {self.threshold} over {self.window} actions"
            return True, reason

        # Also check for cost explosion
        recent_cost = sum(m.costs[-self.window:])
        if recent_cost > 0 and sum(m.outputs[-self.window:]) == 0:
            return True, f"${recent_cost:.3f} spent with zero output"

        return False, ""

    def reactivate(self, agent_id: str) -> None:
        """Reactivate a suspended agent (admin action)."""
        m = self.get_or_create(agent_id)
        m.suspended = False
        m.suspend_reason = ""
        m.scores.clear()
        m.costs.clear()
        m.outputs.clear()
        log.info("agent_reactivated", agent=agent_id)

    def get_rankings(self) -> list[dict]:
        """Get all agents ranked by efficiency."""
        rankings = []
        for agent_id, m in self._metrics.items():
            rankings.append({
                "agent_id": agent_id,
                "efficiency": round(m.current, 4),
                "trend": m.trend,
                "total_cost": round(m.total_cost, 4),
                "actions": len(m.scores),
                "suspended": m.suspended,
            })
        return sorted(rankings, key=lambda x: x["efficiency"], reverse=True)

    def get_stats(self) -> dict:
        """Aggregate efficiency stats."""
        total_cost = sum(m.total_cost for m in self._metrics.values())
        active = sum(1 for m in self._metrics.values() if not m.suspended)
        suspended = sum(1 for m in self._metrics.values() if m.suspended)
        avg_eff = (
            sum(m.current for m in self._metrics.values()) / len(self._metrics)
            if self._metrics else 0
        )
        return {
            "total_agents": len(self._metrics),
            "active": active,
            "suspended": suspended,
            "total_cost": round(total_cost, 4),
            "average_efficiency": round(avg_eff, 4),
            "threshold": self.threshold,
        }

    def on_suspend(self, callback) -> None:
        """Register callback for when an agent gets suspended."""
        self._suspend_callbacks.append(callback)
