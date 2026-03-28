"""Negotiation Engine — how agents decide who does what.

Three modes, selected by context:
- Consensus: group decisions, policy changes, high-stakes
- Auction: task assignment, resource competition
- Round-Robin: routine tasks, fair distribution by specialization
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import structlog

log = structlog.get_logger()


class NegotiationType(str, Enum):
    CONSENSUS = "consensus"
    AUCTION = "auction"
    ROUND_ROBIN = "round_robin"


@dataclass
class NegotiationResult:
    negotiation_type: NegotiationType
    proposal: str
    winner: str | None = None
    votes: dict[str, bool] = field(default_factory=dict)
    bids: dict[str, dict] = field(default_factory=dict)
    participants: list[str] = field(default_factory=list)
    decided_at: datetime = field(default_factory=datetime.utcnow)
    success: bool = False
    reason: str = ""


class NegotiationEngine:
    """Manages all P2P negotiations between agents."""

    def __init__(self):
        self._pending: dict[str, dict] = {}
        self._history: list[NegotiationResult] = []
        self._robin_counters: dict[str, int] = {}  # for round-robin tracking
        self._agent_specializations: dict[str, list[str]] = {}  # agent_id → skill tags

    def register_agent(self, agent_id: str, skills: list[str]) -> None:
        """Register agent specializations for round-robin matching."""
        self._agent_specializations[agent_id] = [s.lower() for s in skills]

    def select_strategy(self, task: str, agent_count: int, is_critical: bool = False) -> NegotiationType:
        """Auto-select negotiation strategy based on context."""
        if is_critical or agent_count <= 3:
            return NegotiationType.CONSENSUS
        if any(kw in task.lower() for kw in ["assign", "claim", "bid", "compete"]):
            return NegotiationType.AUCTION
        return NegotiationType.ROUND_ROBIN

    async def negotiate_consensus(
        self,
        proposal: str,
        voters: list[str],
        get_vote_fn,
        timeout: float = 30.0,
    ) -> NegotiationResult:
        """Run a consensus vote. get_vote_fn(agent_id, proposal) → bool."""
        result = NegotiationResult(
            negotiation_type=NegotiationType.CONSENSUS,
            proposal=proposal,
            participants=voters,
        )

        async def collect_vote(agent_id: str):
            try:
                vote = await asyncio.wait_for(get_vote_fn(agent_id, proposal), timeout=timeout)
                result.votes[agent_id] = vote
            except asyncio.TimeoutError:
                result.votes[agent_id] = False  # abstain = no
            except Exception as e:
                log.error("vote_error", agent=agent_id, error=str(e))
                result.votes[agent_id] = False

        await asyncio.gather(*[collect_vote(a) for a in voters])

        approvals = sum(1 for v in result.votes.values() if v)
        result.success = approvals > len(voters) / 2
        result.winner = "approved" if result.success else "rejected"
        result.reason = f"{approvals}/{len(voters)} votes"

        self._history.append(result)
        log.info("consensus_complete", proposal=proposal[:50], result=result.winner, votes=result.reason)
        return result

    async def negotiate_auction(
        self,
        task: str,
        bidders: list[str],
        get_bid_fn,
        timeout: float = 15.0,
    ) -> NegotiationResult:
        """Run an auction. get_bid_fn(agent_id, task) → {cost, quality, time}."""
        result = NegotiationResult(
            negotiation_type=NegotiationType.AUCTION,
            proposal=task,
            participants=bidders,
        )

        async def collect_bid(agent_id: str):
            try:
                bid = await asyncio.wait_for(get_bid_fn(agent_id, task), timeout=timeout)
                result.bids[agent_id] = bid
            except asyncio.TimeoutError:
                pass
            except Exception as e:
                log.error("bid_error", agent=agent_id, error=str(e))

        await asyncio.gather(*[collect_bid(a) for a in bidders])

        if result.bids:
            # Score: lower cost × higher quality = better
            def bid_score(bid):
                cost = bid.get("cost_estimate", 1.0)
                quality = bid.get("quality_estimate", 0.5)
                speed = bid.get("speed_estimate", 0.5)
                return (quality * 0.5 + speed * 0.3) / max(cost, 0.001)

            winner_id = max(result.bids.items(), key=lambda x: bid_score(x[1]))[0]
            result.winner = winner_id
            result.success = True
            result.reason = f"Best bid from {winner_id}"
        else:
            result.reason = "No bids received"

        self._history.append(result)
        log.info("auction_complete", task=task[:50], winner=result.winner, bids=len(result.bids))
        return result

    def negotiate_round_robin(self, task: str, agents: list[str], task_tags: list[str] | None = None) -> NegotiationResult:
        """Assign task by round-robin, preferring specialists."""
        result = NegotiationResult(
            negotiation_type=NegotiationType.ROUND_ROBIN,
            proposal=task,
            participants=agents,
        )

        if not agents:
            result.reason = "No agents available"
            return result

        # If task_tags provided, prefer agents with matching skills
        if task_tags:
            scored = []
            for agent_id in agents:
                skills = self._agent_specializations.get(agent_id, [])
                match_count = sum(1 for tag in task_tags if any(tag.lower() in s for s in skills))
                scored.append((agent_id, match_count))
            scored.sort(key=lambda x: x[1], reverse=True)
            if scored[0][1] > 0:
                result.winner = scored[0][0]
                result.success = True
                result.reason = f"Specialist match ({scored[0][1]} skills)"
                self._history.append(result)
                return result

        # Pure round-robin fallback
        key = ",".join(sorted(agents))
        idx = self._robin_counters.get(key, 0)
        result.winner = agents[idx % len(agents)]
        result.success = True
        result.reason = f"Round-robin index {idx}"
        self._robin_counters[key] = idx + 1

        self._history.append(result)
        return result

    def get_history(self, limit: int = 20) -> list[dict]:
        return [
            {
                "type": r.negotiation_type.value,
                "proposal": r.proposal[:80],
                "winner": r.winner,
                "success": r.success,
                "reason": r.reason,
                "participants": len(r.participants),
                "decided_at": r.decided_at.isoformat(),
            }
            for r in self._history[-limit:]
        ]
