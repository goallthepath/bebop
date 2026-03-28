"""DNA Evolution — agent personalities that grow through interaction."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import structlog

from openguild.models.agent import AgentConfig, AgentEvolution

log = structlog.get_logger()


class DNAEvolver:
    """Tracks and evolves agent DNA-seeds based on interaction patterns.

    The DNA starts as a fixed seed (personality, values, style) and grows:
    - learned_preferences: what approaches work for this agent
    - adaptations: recorded shifts in behavior
    - efficiency_history: performance over time (feeds natural selection)
    """

    def __init__(self):
        self._adaptation_threshold = 5  # interactions before first adaptation

    def record_interaction(self, config: AgentConfig, trace_data: dict) -> None:
        """Record an interaction and check if DNA should evolve."""
        evo = config.evolution
        evo.total_interactions += 1
        evo.total_tokens += trace_data.get("tokens", 0)
        evo.total_cost += trace_data.get("cost", 0.0)

        # Track efficiency
        efficiency = trace_data.get("efficiency", 0.0)
        evo.efficiency_history.append(efficiency)
        if len(evo.efficiency_history) > 100:
            evo.efficiency_history = evo.efficiency_history[-100:]

        # Check for adaptation triggers
        if evo.total_interactions % self._adaptation_threshold == 0:
            self._check_adaptation(config, trace_data)

    def _check_adaptation(self, config: AgentConfig, trace_data: dict) -> None:
        """Check if the agent should adapt its behavior."""
        evo = config.evolution
        recent = evo.efficiency_history[-self._adaptation_threshold:]
        if not recent:
            return

        avg_recent = sum(recent) / len(recent)
        overall_avg = sum(evo.efficiency_history) / len(evo.efficiency_history) if evo.efficiency_history else 0

        # If recent performance is significantly different from overall
        if len(evo.efficiency_history) > self._adaptation_threshold * 2:
            delta = avg_recent - overall_avg
            if abs(delta) > 0.1 * overall_avg:
                direction = "improving" if delta > 0 else "declining"
                adaptation = {
                    "timestamp": datetime.utcnow().isoformat(),
                    "interaction": evo.total_interactions,
                    "direction": direction,
                    "delta": round(delta, 4),
                    "recent_avg": round(avg_recent, 4),
                    "overall_avg": round(overall_avg, 4),
                }
                evo.adaptations.append(adaptation)
                log.info("dna_adaptation", agent=config.name, **adaptation)

    def learn_preference(self, config: AgentConfig, key: str, value: str) -> None:
        """Record a learned preference from successful interactions."""
        config.evolution.learned_preferences[key] = value
        log.debug("dna_learned", agent=config.name, key=key, value=value[:50])

    def get_evolution_summary(self, config: AgentConfig) -> dict:
        """Get a summary of how this agent has evolved."""
        evo = config.evolution
        recent_eff = evo.efficiency_history[-10:] if evo.efficiency_history else []
        return {
            "total_interactions": evo.total_interactions,
            "total_cost": round(evo.total_cost, 4),
            "total_tokens": evo.total_tokens,
            "adaptations_count": len(evo.adaptations),
            "last_adaptation": evo.adaptations[-1] if evo.adaptations else None,
            "learned_preferences": len(evo.learned_preferences),
            "current_efficiency": round(sum(recent_eff) / len(recent_eff), 4) if recent_eff else 0,
            "efficiency_trend": "improving" if len(recent_eff) > 1 and recent_eff[-1] > recent_eff[0] else "stable",
        }

    def export_dna(self, config: AgentConfig) -> dict:
        """Export the full DNA state for persistence."""
        return {
            "seed": config.dna.model_dump(),
            "instructions": config.instructions,
            "evolution": config.evolution.model_dump(),
        }
