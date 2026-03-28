"""Tests for agent runtime — DNA evolution, efficiency, trust levels."""

import pytest

from openguild.models.agent import (
    AgentConfig, AgentState, AgentStatus, DNASeed, TrustLevel,
    AgentPermissions, AgentEvolution,
)
from openguild.runtime.dna import DNAEvolver
from openguild.runtime.efficiency import EfficiencyMonitor


# ── Agent Config ──

class TestAgentConfig:
    def test_create_minimal(self):
        config = AgentConfig(name="TestAgent")
        assert config.name == "TestAgent"
        assert config.model == "kimi-for-coding"
        assert config.status == AgentStatus.IDLE
        assert config.trust.level == 5

    def test_create_full(self):
        config = AgentConfig(
            name="Spike", role="Lead",
            dna=DNASeed(personality="Direct", values=["accuracy"], temperature=0.3),
            tools=["web_search", "exec"],
            skills=["IP Tracing", "Network Forensics"],
            trust=TrustLevel(level=8),
            permissions=AgentPermissions(budget_limit=5.0, auto_approve=True),
            guilds=["bebop"],
        )
        assert config.dna.personality == "Direct"
        assert config.dna.temperature == 0.3
        assert len(config.tools) == 2
        assert len(config.skills) == 2
        assert config.trust.level == 8
        assert config.permissions.auto_approve is True
        assert "bebop" in config.guilds
        assert "IP Tracing" in config.skills


class TestTrustLevel:
    def test_default_can_execute(self):
        trust = TrustLevel(level=5)
        assert trust.can_execute("web_search") is True

    def test_low_trust_needs_approval(self):
        trust = TrustLevel(level=2)
        assert trust.needs_approval("web_search") is True

    def test_high_trust_no_approval(self):
        trust = TrustLevel(level=8)
        assert trust.needs_approval("exec") is False

    def test_override_per_tool(self):
        trust = TrustLevel(level=6, override_tools={"exec": 9})
        assert trust.can_execute("web_search") is True  # default threshold 5
        assert trust.can_execute("exec") is False  # needs 9, has 6


class TestAgentState:
    def test_initial_state(self):
        state = AgentState(agent_id="test")
        assert state.status == AgentStatus.IDLE
        assert state.session_cost == 0.0
        assert state.efficiency == 1.0

    def test_is_efficient(self):
        state = AgentState(agent_id="test", efficiency=0.5)
        assert state.is_efficient(threshold=0.3) is True
        assert state.is_efficient(threshold=0.8) is False

    def test_uptime(self):
        state = AgentState(agent_id="test")
        assert state.uptime_seconds >= 0


# ── DNA Evolution ──

class TestDNAEvolver:
    def test_record_interaction(self):
        evolver = DNAEvolver()
        config = AgentConfig(name="Test")
        evolver.record_interaction(config, {"tokens": 100, "cost": 0.01, "efficiency": 0.8})
        assert config.evolution.total_interactions == 1
        assert config.evolution.total_tokens == 100
        assert config.evolution.total_cost == 0.01

    def test_efficiency_history_tracked(self):
        evolver = DNAEvolver()
        config = AgentConfig(name="Test")
        for i in range(10):
            evolver.record_interaction(config, {"tokens": 100, "cost": 0.01, "efficiency": 0.5 + i * 0.05})
        assert len(config.evolution.efficiency_history) == 10

    def test_learn_preference(self):
        evolver = DNAEvolver()
        config = AgentConfig(name="Test")
        evolver.learn_preference(config, "response_format", "json")
        assert config.evolution.learned_preferences["response_format"] == "json"

    def test_evolution_summary(self):
        evolver = DNAEvolver()
        config = AgentConfig(name="Test")
        for i in range(5):
            evolver.record_interaction(config, {"tokens": 100, "cost": 0.01, "efficiency": 0.8})
        summary = evolver.get_evolution_summary(config)
        assert summary["total_interactions"] == 5
        assert summary["current_efficiency"] == 0.8

    def test_adaptation_triggers(self):
        evolver = DNAEvolver()
        evolver._adaptation_threshold = 3
        config = AgentConfig(name="Test")
        # Record declining efficiency
        for eff in [0.9, 0.8, 0.7, 0.3, 0.2, 0.1]:
            evolver.record_interaction(config, {"tokens": 100, "cost": 0.01, "efficiency": eff})
        assert len(config.evolution.adaptations) >= 1

    def test_export_dna(self):
        evolver = DNAEvolver()
        config = AgentConfig(name="Test", dna=DNASeed(personality="Bold"))
        export = evolver.export_dna(config)
        assert export["seed"]["personality"] == "Bold"
        assert "evolution" in export


# ── Efficiency Monitor ──

class TestEfficiencyMonitor:
    def test_record_and_score(self):
        monitor = EfficiencyMonitor(threshold=0.3, window=5)
        score = monitor.record("agent1", cost=0.01, output_tokens=500)
        assert score > 0

    def test_should_not_suspend_early(self):
        monitor = EfficiencyMonitor(threshold=0.3, window=5)
        monitor.record("agent1", cost=0.01, output_tokens=500)
        should, reason = monitor.should_suspend("agent1")
        assert should is False
        assert reason == "insufficient_data"

    def test_should_suspend_low_efficiency(self):
        monitor = EfficiencyMonitor(threshold=0.5, window=3)
        for _ in range(5):
            monitor.record("agent1", cost=1.0, output_tokens=1)  # terrible efficiency
        should, reason = monitor.should_suspend("agent1")
        assert should is True
        assert "below threshold" in reason

    def test_should_not_suspend_good_agent(self):
        monitor = EfficiencyMonitor(threshold=0.3, window=3)
        for _ in range(5):
            monitor.record("agent1", cost=0.001, output_tokens=5000)  # great efficiency
        should, _ = monitor.should_suspend("agent1")
        assert should is False

    def test_reactivate(self):
        monitor = EfficiencyMonitor(threshold=0.5, window=3)
        for _ in range(5):
            monitor.record("agent1", cost=1.0, output_tokens=1)
        monitor.reactivate("agent1")
        metric = monitor.get_or_create("agent1")
        assert metric.suspended is False
        assert len(metric.scores) == 0

    def test_rankings(self):
        monitor = EfficiencyMonitor()
        monitor.record("good_agent", cost=0.001, output_tokens=5000)
        monitor.record("bad_agent", cost=1.0, output_tokens=1)
        rankings = monitor.get_rankings()
        assert rankings[0]["agent_id"] == "good_agent"
        assert rankings[1]["agent_id"] == "bad_agent"

    def test_stats(self):
        monitor = EfficiencyMonitor()
        monitor.record("a1", cost=0.1, output_tokens=100)
        monitor.record("a2", cost=0.2, output_tokens=200)
        stats = monitor.get_stats()
        assert stats["total_agents"] == 2
        assert stats["total_cost"] == pytest.approx(0.3, abs=0.01)

    def test_zero_cost_handling(self):
        monitor = EfficiencyMonitor()
        score = monitor.record("agent", cost=0.0, output_tokens=100)
        assert score == 1.0  # default for zero cost

    def test_trend_detection(self):
        monitor = EfficiencyMonitor()
        # Improving trend
        for tokens in [100, 200, 500, 1000, 2000]:
            monitor.record("agent", cost=0.01, output_tokens=tokens)
        metric = monitor.get_or_create("agent")
        assert metric.trend == "improving"
