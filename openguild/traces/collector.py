"""Trace Collector — in-memory + PostgreSQL persistence."""

from __future__ import annotations

import asyncio
from collections import deque

import structlog

from openguild.models import TraceRecord

log = structlog.get_logger()


class TraceCollector:
    """Collects full traces. Dual storage: in-memory (hot) + Postgres (cold)."""

    def __init__(self, max_memory: int = 10000, persist: bool = True):
        self._traces: deque[TraceRecord] = deque(maxlen=max_memory)
        self._by_agent: dict[str, deque[TraceRecord]] = {}
        self._persist = persist
        self._write_queue: asyncio.Queue[TraceRecord] = asyncio.Queue()
        self._writer_task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._persist:
            self._writer_task = asyncio.create_task(self._db_writer())

    async def stop(self) -> None:
        if self._writer_task:
            self._writer_task.cancel()

    async def record(self, trace: TraceRecord) -> None:
        """Record a trace to memory and queue for DB persistence."""
        self._traces.append(trace)
        if trace.agent_id not in self._by_agent:
            self._by_agent[trace.agent_id] = deque(maxlen=1000)
        self._by_agent[trace.agent_id].append(trace)

        if self._persist:
            await self._write_queue.put(trace)

        log.debug("trace_recorded",
            agent=trace.agent_id, task=trace.task[:50],
            tokens=trace.input_tokens + trace.output_tokens,
            cost=f"${trace.cost_usd:.4f}",
            duration=f"{trace.duration_ms}ms",
        )

    def get_recent(self, limit: int = 50) -> list[dict]:
        traces = list(self._traces)[-limit:]
        return [t.model_dump(mode="json") for t in reversed(traces)]

    def get_by_agent(self, agent_id: str, limit: int = 20) -> list[dict]:
        agent_traces = list(self._by_agent.get(agent_id, []))[-limit:]
        return [t.model_dump(mode="json") for t in reversed(agent_traces)]

    def get_stats(self) -> dict:
        total_cost = sum(t.cost_usd for t in self._traces)
        total_tokens = sum(t.input_tokens + t.output_tokens for t in self._traces)
        by_agent = {}
        for agent_id, traces in self._by_agent.items():
            tlist = list(traces)
            by_agent[agent_id] = {
                "traces": len(tlist),
                "cost": round(sum(t.cost_usd for t in tlist), 4),
                "tokens": sum(t.input_tokens + t.output_tokens for t in tlist),
                "avg_duration_ms": round(sum(t.duration_ms for t in tlist) / max(len(tlist), 1)),
                "tools_used": list(set(tc.tool for t in tlist for tc in (t.tools_called if hasattr(t, 'tools_called') and isinstance(t.tools_called, list) else []))),
            }
        return {
            "total_traces": len(self._traces),
            "total_cost": round(total_cost, 4),
            "total_tokens": total_tokens,
            "by_agent": by_agent,
        }

    async def _db_writer(self) -> None:
        """Background task: batch-write traces to PostgreSQL."""
        try:
            while True:
                batch = []
                try:
                    # Collect up to 10 traces or wait 5 seconds
                    trace = await asyncio.wait_for(self._write_queue.get(), timeout=5.0)
                    batch.append(trace)
                    # Drain queue for batch
                    while not self._write_queue.empty() and len(batch) < 10:
                        batch.append(self._write_queue.get_nowait())
                except asyncio.TimeoutError:
                    pass

                if batch:
                    try:
                        from openguild.db_repos import TraceRepository
                        repo = TraceRepository()
                        for t in batch:
                            await repo.save(t.model_dump(mode="json"))
                    except Exception as e:
                        log.error("trace_db_write_error", error=str(e), batch_size=len(batch))
        except asyncio.CancelledError:
            pass
