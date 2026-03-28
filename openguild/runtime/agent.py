"""Agent runtime - the beating heart of every agent.

Fully wired with:
- Core loop: perceive -> think -> negotiate -> act -> log -> evaluate
- Auto-loop: background message processing, cron, idle actions
- Circuit breaker: retry with backoff on LLM failures
- Rate limiter: token throttling per agent/guild
- Approval flow: pending tool calls resolved end-to-end
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import TYPE_CHECKING

import structlog

from openguild.models import ApprovalRequest, ChannelType, ContentBlock, Message, ToolCallTrace, TraceRecord
from openguild.models.agent import AgentConfig, AgentState, AgentStatus
from openguild.runtime.recovery import CircuitBreaker, retry_with_backoff

if TYPE_CHECKING:
    from openguild.communication.bus import MessageBus
    from openguild.memory.pool import SharedMemoryPool
    from openguild.providers.base import LLMProvider
    from openguild.runtime.dna import DNAEvolver
    from openguild.runtime.efficiency import EfficiencyMonitor
    from openguild.runtime.loop import AgentAutoLoop, ApprovalManager, RateLimiter
    from openguild.tools.registry import ToolRegistry
    from openguild.traces.collector import TraceCollector

log = structlog.get_logger()


class Agent:
    """A living agent in the OpenGuild system."""

    def __init__(
        self,
        config: AgentConfig,
        provider: LLMProvider,
        bus: MessageBus,
        memory: SharedMemoryPool,
        tools: ToolRegistry,
        traces: TraceCollector,
        approval_manager: "ApprovalManager | None" = None,
        rate_limiter: "RateLimiter | None" = None,
        efficiency_monitor: "EfficiencyMonitor | None" = None,
        dna_evolver: "DNAEvolver | None" = None,
    ):
        self.config = config
        self.provider = provider
        self.bus = bus
        self.memory = memory
        self.tools = tools
        self.traces = traces
        self.approval_manager = approval_manager
        self.rate_limiter = rate_limiter
        self._efficiency_monitor = efficiency_monitor
        self._dna_evolver = dna_evolver

        self.state = AgentState(agent_id=config.id)
        self._running = False
        self._task_queue: asyncio.Queue[dict] = asyncio.Queue()
        self._log = log.bind(agent=config.name, agent_id=config.id)
        self._circuit = CircuitBreaker(failure_threshold=5, cooldown_seconds=60)
        self._auto_loop: AgentAutoLoop | None = None

    @property
    def id(self) -> str:
        return self.config.id

    @property
    def name(self) -> str:
        return self.config.name

    # Lifecycle

    async def start(self) -> None:
        """Boot the agent - subscribe to channels, start auto-loop."""
        self._running = True
        self.state.status = AgentStatus.ONLINE
        self.state.uptime_start = datetime.utcnow()

        await self.bus.subscribe("world", self._on_message)
        await self.bus.subscribe("mission", self._on_message)
        await self.bus.subscribe("guild", self._on_message)
        for guild_id in self.config.guilds:
            await self.bus.subscribe(f"guild:{guild_id}", self._on_message)
        await self.bus.subscribe(f"agent:{self.id}", self._on_message)

        from openguild.runtime.loop import AgentAutoLoop

        self._auto_loop = AgentAutoLoop(self)
        await self._auto_loop.start()

        self._log.info("agent_started", guilds=self.config.guilds, tools=self.config.tools, trust=self.config.trust.level)

    async def stop(self) -> None:
        """Gracefully shut down the agent."""
        self._running = False
        self.state.status = AgentStatus.IDLE
        if self._auto_loop:
            await self._auto_loop.stop()
        await self.bus.unsubscribe_all(self.id)
        self._log.info("agent_stopped")

    async def suspend(self, reason: str = "efficiency_below_threshold") -> None:
        """Suspend an inefficient agent."""
        self._running = False
        self.state.status = AgentStatus.SUSPENDED
        if self._auto_loop:
            await self._auto_loop.stop()
        self._log.warning("agent_suspended", reason=reason, efficiency=self.state.efficiency)
        await self.bus.publish("world", Message(
            channel=ChannelType.WORLD,
            sender_id=self.id,
            sender_name=self.name,
            blocks=[ContentBlock(type="status", content=f"{self.name} suspended: {reason}", sc="#d44454")],
        ))

    # Core loop

    async def run_task(
        self,
        task: str,
        channel: ChannelType = ChannelType.MISSION,
        allow_tools: bool = True,
    ) -> Message:
        """Execute a full perceive -> think -> act cycle for a task."""
        if self.rate_limiter:
            allowed, reason = self.rate_limiter.check(self.id, self.config.guilds)
            if not allowed:
                self._log.warning("rate_limited", reason=reason)
                return Message(
                    channel=channel,
                    sender_id=self.id,
                    sender_name=self.name,
                    blocks=[ContentBlock(type="status", content=f"Rate limited: {reason}", sc="#d44454")],
                )

        self.state.status = AgentStatus.BUSY
        self.state.current_task = task
        self.state.last_active = datetime.utcnow()

        start_time = time.monotonic()
        trace = TraceRecord(agent_id=self.id, task=task, channel=channel.value)

        try:
            context = await self._perceive()
            system_prompt = self._build_system_prompt(context)
            messages = [{"role": "user", "content": task}]
            blocks: list[ContentBlock] = []
            reasoning_steps: list[str] = []
            total_input_tokens = 0
            total_output_tokens = 0
            total_cost = 0.0
            final_text = ""

            for _ in range(8):
                response = await self._complete_with_retry(system_prompt, messages, allow_tools=allow_tools)
                total_input_tokens += response.input_tokens
                total_output_tokens += response.output_tokens
                total_cost += response.cost

                if response.reasoning:
                    reasoning_steps.append(response.reasoning)

                if not response.tool_calls:
                    final_text = response.text
                    break

                messages.append(response.assistant_message)
                if response.text:
                    blocks.append(ContentBlock(type="text", content=response.text))

                for tool_call in response.tool_calls:
                    if self.config.trust.needs_approval(tool_call.tool):
                        approved = await self._request_and_wait_approval(tool_call, channel)
                        if not approved:
                            tool_result = "[denied] Tool execution was not approved."
                            blocks.append(ContentBlock(
                                type="tool_call",
                                tool=tool_call.tool,
                                params=str(tool_call.params),
                                status="denied",
                            ))
                            trace.tools_called.append(ToolCallTrace(
                                tool=tool_call.tool,
                                params=str(tool_call.params),
                                result=tool_result,
                                duration_ms=0,
                            ))
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "name": tool_call.tool,
                                "content": tool_result,
                            })
                            continue

                    tc_start = time.monotonic()
                    tool_result = await self.tools.execute(tool_call.tool, tool_call.params)
                    tc_duration = int((time.monotonic() - tc_start) * 1000)

                    blocks.append(ContentBlock(
                        type="tool_call",
                        tool=tool_call.tool,
                        params=str(tool_call.params),
                        result=tool_result,
                        duration=f"{tc_duration}ms",
                    ))
                    trace.tools_called.append(ToolCallTrace(
                        tool=tool_call.tool,
                        params=str(tool_call.params),
                        result=tool_result[:500],
                        duration_ms=tc_duration,
                    ))
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": tool_call.tool,
                        "content": tool_result,
                    })

                    if tool_call.tool in ("web_search", "research", "analyze"):
                        await self.memory.set(
                            f"{self.id}:{tool_call.tool}:{task[:30]}",
                            tool_result[:500],
                            agent_id=self.id,
                        )
                        trace.memory_writes.append(f"{tool_call.tool}:{task[:30]}")
            else:
                raise RuntimeError("Exceeded maximum Kimi tool-call rounds")

            trace.provider = self.config.provider
            trace.model = self.config.model
            trace.input_tokens = total_input_tokens
            trace.output_tokens = total_output_tokens
            trace.cost_usd = total_cost

            if reasoning_steps:
                trace.reasoning = "\n\n".join(reasoning_steps)
                blocks.insert(0, ContentBlock(type="thinking", content=trace.reasoning))

            if final_text:
                blocks.append(ContentBlock(type="text", content=final_text))
                trace.result = final_text

            duration_ms = int((time.monotonic() - start_time) * 1000)
            trace.duration_ms = duration_ms
            trace.action = "task_complete"

            self.state.session_cost += total_cost
            self.state.session_tokens += total_input_tokens + total_output_tokens
            self.state.last_active = datetime.utcnow()

            if self.rate_limiter:
                self.rate_limiter.record(
                    self.id,
                    total_input_tokens + total_output_tokens,
                    self.config.guilds,
                )

            self._update_efficiency(trace)

            if not self.state.is_efficient():
                await self.suspend("efficiency below threshold")

            await self.traces.record(trace)

            msg = Message(
                channel=channel,
                sender_id=self.id,
                sender_name=self.name,
                blocks=blocks,
                tokens=total_input_tokens + total_output_tokens,
                model=self.config.model,
            )
            await self.bus.publish(channel.value, msg)

            self._log.info(
                "task_complete",
                task=task[:60],
                duration_ms=duration_ms,
                cost=f"${total_cost:.4f}",
                tokens=total_input_tokens + total_output_tokens,
            )
            return msg

        except Exception as exc:
            self.state.status = AgentStatus.ERROR
            self.state.health = max(0, self.state.health - 5)
            self._log.error("task_failed", task=task[:60], error=str(exc))
            trace.action = "task_failed"
            trace.result = str(exc)
            await self.traces.record(trace)

            err_msg = Message(
                channel=channel,
                sender_id=self.id,
                sender_name=self.name,
                blocks=[ContentBlock(type="status", content=f"Error: {str(exc)[:200]}", sc="#d44454")],
            )
            await self.bus.publish(channel.value, err_msg)
            return err_msg

        finally:
            if self.state.status == AgentStatus.BUSY:
                self.state.status = AgentStatus.ONLINE
            self.state.current_task = None

    # Internal

    async def _perceive(self) -> dict:
        """Gather context from shared memory and recent messages."""
        recent_memory = await self.memory.get_recent(limit=20)
        agent_memory = await self.memory.get_agent(self.id, limit=10)
        return {
            "shared_memory": recent_memory,
            "agent_memory": agent_memory,
            "guilds": self.config.guilds,
            "skills": self.config.skills,
            "current_time": datetime.utcnow().isoformat(),
        }

    def _build_system_prompt(self, context: dict) -> str:
        """Build the full system prompt from DNA seed plus context."""
        dna = self.config.dna
        parts = [
            f"You are {self.name}, {self.config.role}.",
            f"Personality: {dna.personality}" if dna.personality else "",
            f"Values: {', '.join(dna.values)}" if dna.values else "",
            f"Communication style: {dna.style}" if dna.style else "",
            f"Skills: {', '.join(self.config.skills)}" if self.config.skills else "",
            "",
            self.config.instructions,
            "",
            f"Current time: {context['current_time']}",
            f"Your guilds: {', '.join(self.config.guilds)}",
        ]

        prefs = self.config.evolution.learned_preferences
        if not isinstance(prefs, dict):
            self._log.warning("invalid_learned_preferences_type", actual_type=type(prefs).__name__)
            prefs = {}
        if prefs:
            parts.append("\nLearned preferences:")
            for key, value in list(prefs.items())[:5]:
                parts.append(f"  - {key}: {value}")

        if context["shared_memory"]:
            parts.append("\nRecent shared memory:")
            for item in context["shared_memory"][-5:]:
                parts.append(f"  - {item}")

        return "\n".join(part for part in parts if part is not None)

    def _get_tool_definitions(self, allow_tools: bool = True) -> list[dict]:
        """Get tool definitions for LLM function calling."""
        if not allow_tools:
            return []
        return [self.tools.get_definition(tool) for tool in self.config.tools if self.tools.has(tool)]

    async def _complete_with_retry(self, system_prompt: str, messages: list[dict], allow_tools: bool = True):
        async def do_llm_call():
            return await self.provider.complete(
                model=self.config.model,
                system=system_prompt,
                messages=messages,
                tools=self._get_tool_definitions(allow_tools=allow_tools),
                temperature=self.config.dna.temperature,
            )

        return await retry_with_backoff(
            do_llm_call,
            max_retries=3,
            base_delay=1.0,
            circuit=self._circuit,
        )

    def _update_efficiency(self, trace: TraceRecord) -> None:
        """Update efficiency score and feed central monitors."""
        if trace.cost_usd > 0:
            value = trace.output_tokens / max(trace.cost_usd, 0.0001)
            self.config.evolution.efficiency_history.append(value)
            window = self.config.evolution.efficiency_history[-10:]
            self.state.efficiency = sum(window) / len(window)
        self.config.evolution.total_interactions += 1
        self.config.evolution.total_tokens += trace.input_tokens + trace.output_tokens
        self.config.evolution.total_cost += trace.cost_usd

        if hasattr(self, "_efficiency_monitor") and self._efficiency_monitor:
            self._efficiency_monitor.record(
                self.id,
                trace.cost_usd,
                trace.output_tokens,
                quality=trace.quality_score or 1.0,
            )

        if hasattr(self, "_dna_evolver") and self._dna_evolver:
            self._dna_evolver.record_interaction(self.config, {
                "tokens": trace.input_tokens + trace.output_tokens,
                "cost": trace.cost_usd,
                "efficiency": self.state.efficiency,
            })

    async def _request_and_wait_approval(self, tool_call, channel: ChannelType) -> bool:
        """Request approval and wait for commander decision."""
        if not self.approval_manager:
            self._log.warning("no_approval_manager", tool=tool_call.tool)
            return False

        request = ApprovalRequest(
            agent_id=self.id,
            action=f"{tool_call.tool}: {tool_call.params}",
            tool=tool_call.tool,
            params=str(tool_call.params),
        )

        await self.approval_manager.request(
            request.id,
            self.id,
            tool_call.tool,
            tool_call.params,
            context=f"Agent {self.name} in {channel.value}",
        )

        await self.bus.publish("main", Message(
            channel=ChannelType.MAIN,
            sender_id=self.id,
            sender_name=self.name,
            blocks=[ContentBlock(
                type="status",
                content=f"Approval needed: {tool_call.tool}({str(tool_call.params)[:100]})",
                sc="#dfa030",
            )],
        ))

        approved = await self.approval_manager.wait_for_decision(request.id, timeout=300.0)
        self._log.info("approval_result", tool=tool_call.tool, approved=approved)
        return approved

    async def _on_message(self, message: dict) -> None:
        """Handle incoming messages from subscribed channels."""
        await self._task_queue.put(message)
