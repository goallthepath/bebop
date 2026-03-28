"""Agent autonomous loop — background processing, message reactions, cron tasks.

Agents don't just wait for invoke(). They:
1. Listen to channels and react to relevant messages
2. Run periodic checks (cron-like)
3. Self-initiate research when idle
4. Delegate to peers via negotiation
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta

import structlog

from openguild.models import ChannelType, ContentBlock, Message
from openguild.models.agent import AgentStatus

log = structlog.get_logger()


class AgentAutoLoop:
    """Autonomous behavior engine that runs alongside the agent."""

    def __init__(self, agent):
        self.agent = agent
        self._running = False
        self._message_task: asyncio.Task | None = None
        self._cron_task: asyncio.Task | None = None
        self._idle_threshold = 45  # seconds before auto-action
        self._cron_interval = 25  # seconds between cron checks

    async def start(self) -> None:
        self._running = True
        self._message_task = asyncio.create_task(self._message_loop())
        self._cron_task = asyncio.create_task(self._cron_loop())
        log.debug("auto_loop_started", agent=self.agent.name)

    async def stop(self) -> None:
        self._running = False
        if self._message_task:
            self._message_task.cancel()
        if self._cron_task:
            self._cron_task.cancel()

    async def _message_loop(self) -> None:
        """Process incoming messages and decide whether to react."""
        try:
            while self._running:
                try:
                    msg = await asyncio.wait_for(self.agent._task_queue.get(), timeout=5.0)
                    await self._handle_message(msg)
                except asyncio.TimeoutError:
                    continue
                except Exception as e:
                    log.error("message_loop_error", agent=self.agent.name, error=str(e))
                    await asyncio.sleep(1)
        except asyncio.CancelledError:
            pass

    async def _handle_message(self, msg: dict) -> None:
        """Analyze incoming message and decide if this agent should respond."""
        if self.agent.state.status == AgentStatus.SUSPENDED:
            return
        if self.agent.state.status == AgentStatus.BUSY:
            return  # don't interrupt current task

        sender = msg.get("sender_id", "")
        if sender == self.agent.id:
            return  # don't respond to self

        content = ""
        blocks = msg.get("blocks", [])
        for b in blocks:
            if isinstance(b, dict) and b.get("type") in {"text", "status"}:
                content += b.get("content", "") + " "

        if not content.strip():
            return
        if content.strip().lower().startswith("error:"):
            return

        # Live chat speaking is centrally arbitrated by the autonomy director.
        # Agents still read every message here for future local heuristics, but
        # they do not free-fire replies from their private queues anymore.
        return

    def _message_priority(self, content_lower: str, sender_name: str, *, is_mentioned: bool, is_broadcast: bool) -> float:
        score = 0.18
        if is_mentioned:
            score += 0.35
        if is_broadcast:
            score += 0.12
        if sender_name.lower() == "commander":
            score += 0.2
        if any(token in content_lower for token in ("urgent", "critical", "asap", "now", "sofort")):
            score += 0.22
        if any(token in content_lower for token in ("error", "bug", "fix", "broken", "blocked", "debug", "failed")):
            score += 0.22
        if any(token in content_lower for token in ("task", "mission", "world model", "tool", "skill", "autonom")):
            score += 0.12
        return min(score, 1.0)

    def _role_fit_score(self, *, is_mentioned: bool, is_relevant: bool, is_tool_relevant: bool, is_role_relevant: bool) -> float:
        score = 0.05
        if is_mentioned:
            score += 0.2
        if is_relevant:
            score += 0.3
        if is_tool_relevant:
            score += 0.25
        if is_role_relevant:
            score += 0.2
        return min(score, 1.0)

    def _persona_bias(self) -> float:
        temperature = max(0.0, min(getattr(self.agent.config.dna, "temperature", 0.7), 1.2))
        return 0.08 + min(temperature / 2.4, 0.45)

    def _response_delay(self, priority: float, role_fit: float, is_mentioned: bool) -> float:
        base = 1.6 - priority
        if is_mentioned:
            base -= 0.35
        base -= role_fit * 0.45
        jitter = random.uniform(0.05, 0.55)
        return max(0.05, min(base + jitter, 1.8))

    async def _cron_loop(self) -> None:
        """Periodic tasks: health checks, idle detection, auto-research."""
        try:
            while self._running:
                await asyncio.sleep(self._cron_interval)
                if self.agent.state.status == AgentStatus.SUSPENDED:
                    continue
                if self.agent.state.status == AgentStatus.BUSY:
                    continue

                # Check if idle too long → auto-research
                idle_seconds = (datetime.utcnow() - self.agent.state.last_active).total_seconds()
                if idle_seconds > self._idle_threshold:
                    await self._idle_action()

                # Update health based on error rate
                await self._update_health()

        except asyncio.CancelledError:
            pass

    async def _idle_action(self) -> None:
        """When agent is idle, do something useful."""
        return

    async def _update_health(self) -> None:
        """Update agent health based on recent performance."""
        evo = self.agent.config.evolution
        if not evo.efficiency_history:
            return

        recent = evo.efficiency_history[-5:]
        avg = sum(recent) / len(recent)

        if avg > 0.7:
            self.agent.state.health = min(100, self.agent.state.health + 1)
        elif avg < 0.3:
            self.agent.state.health = max(0, self.agent.state.health - 2)


class ApprovalManager:
    """Manages the approval flow end-to-end.

    When an agent needs approval:
    1. Request queued
    2. Commander notified via WebSocket
    3. Commander approves/denies
    4. Agent's pending tool call is executed or cancelled
    5. Agent continues with result
    """

    def __init__(self):
        self._pending: dict[str, dict] = {}
        self._results: dict[str, asyncio.Event] = {}

    async def request(self, request_id: str, agent_id: str, tool: str, params, context: str = "") -> None:
        """Queue an approval request."""
        self._pending[request_id] = {
            "id": request_id,
            "agent_id": agent_id,
            "tool": tool,
            "params": str(params),
            "context": context,
            "risk_level": self._assess_risk(tool),
            "status": "pending",
            "created_at": datetime.utcnow().isoformat(),
        }
        self._results[request_id] = asyncio.Event()

    async def wait_for_decision(self, request_id: str, timeout: float = 300.0) -> bool:
        """Wait for commander to approve or deny. Returns True if approved."""
        event = self._results.get(request_id)
        if not event:
            return False
        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
            return self._pending.get(request_id, {}).get("status") == "approved"
        except asyncio.TimeoutError:
            self._pending[request_id]["status"] = "expired"
            log.warning("approval_expired", request_id=request_id)
            return False

    def resolve(self, request_id: str, approved: bool) -> bool:
        """Commander resolves an approval request."""
        if request_id not in self._pending:
            return False
        self._pending[request_id]["status"] = "approved" if approved else "denied"
        self._pending[request_id]["decided_at"] = datetime.utcnow().isoformat()
        event = self._results.get(request_id)
        if event:
            event.set()
        log.info("approval_resolved", request_id=request_id, approved=approved)
        return True

    def get_pending(self) -> list[dict]:
        return [r for r in self._pending.values() if r["status"] == "pending"]

    def get_all(self) -> list[dict]:
        return list(self._pending.values())

    def _assess_risk(self, tool: str) -> str:
        high_risk = {"exec", "browser", "write_file"}
        if tool in high_risk:
            return "high"
        return "medium"


class RateLimiter:
    """Token-based rate limiting per agent and per guild."""

    def __init__(self):
        self._agent_tokens: dict[str, list[tuple[datetime, int]]] = {}
        self._guild_tokens: dict[str, list[tuple[datetime, int]]] = {}
        self._agent_limits: dict[str, int] = {}  # tokens per minute
        self._guild_limits: dict[str, int] = {}

    def set_agent_limit(self, agent_id: str, tokens_per_minute: int) -> None:
        self._agent_limits[agent_id] = tokens_per_minute

    def set_guild_limit(self, guild_id: str, tokens_per_minute: int) -> None:
        self._guild_limits[guild_id] = tokens_per_minute

    def check(self, agent_id: str, guild_ids: list[str] | None = None) -> tuple[bool, str]:
        """Check if agent can make a request. Returns (allowed, reason)."""
        now = datetime.utcnow()
        cutoff = now - timedelta(minutes=1)

        # Check agent limit
        if agent_id in self._agent_limits:
            recent = self._agent_tokens.get(agent_id, [])
            recent = [(t, n) for t, n in recent if t > cutoff]
            self._agent_tokens[agent_id] = recent
            total = sum(n for _, n in recent)
            if total >= self._agent_limits[agent_id]:
                return False, f"Agent rate limit: {total}/{self._agent_limits[agent_id]} tokens/min"

        # Check guild limits
        for gid in (guild_ids or []):
            if gid in self._guild_limits:
                recent = self._guild_tokens.get(gid, [])
                recent = [(t, n) for t, n in recent if t > cutoff]
                self._guild_tokens[gid] = recent
                total = sum(n for _, n in recent)
                if total >= self._guild_limits[gid]:
                    return False, f"Guild {gid} rate limit: {total}/{self._guild_limits[gid]} tokens/min"

        return True, ""

    def record(self, agent_id: str, tokens: int, guild_ids: list[str] | None = None) -> None:
        """Record token usage."""
        now = datetime.utcnow()
        if agent_id not in self._agent_tokens:
            self._agent_tokens[agent_id] = []
        self._agent_tokens[agent_id].append((now, tokens))

        for gid in (guild_ids or []):
            if gid not in self._guild_tokens:
                self._guild_tokens[gid] = []
            self._guild_tokens[gid].append((now, tokens))
