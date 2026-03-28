"""Memory Persistence — periodic sync from Redis (hot) to PostgreSQL (cold).

Ensures shared memory survives Redis restarts.
Runs as a background task, syncs every N seconds.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime

import structlog
from sqlalchemy import Column, String, Text, DateTime, select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from openguild.db import async_session, Base

log = structlog.get_logger()


class MemorySnapshotRow(Base):
    __tablename__ = "memory_snapshots"

    key = Column(String(256), primary_key=True)
    value = Column(Text, nullable=False)
    agent_id = Column(String(32), default="system")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MemoryPersistence:
    """Syncs Redis shared memory to PostgreSQL for durability."""

    def __init__(self, memory_pool, sync_interval: int = 30):
        self._pool = memory_pool
        self._interval = sync_interval
        self._task: asyncio.Task | None = None
        self._last_keys: set[str] = set()

    async def start(self) -> None:
        self._task = asyncio.create_task(self._sync_loop())
        log.info("memory_persistence_started", interval=self._interval)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def restore_from_db(self) -> int:
        """On startup, restore memory from Postgres back to Redis."""
        count = 0
        try:
            async with async_session() as session:
                result = await session.execute(select(MemorySnapshotRow))
                rows = result.scalars().all()
                for row in rows:
                    await self._pool.set(row.key, row.value, agent_id=row.agent_id)
                    count += 1
            log.info("memory_restored", count=count)
        except Exception as e:
            log.warning("memory_restore_failed", error=str(e))
        return count

    async def snapshot_to_db(self) -> int:
        """Snapshot current Redis memory to Postgres."""
        count = 0
        try:
            if not self._pool._redis:
                return 0
            async with async_session() as session:
                async for key in self._pool._redis.scan_iter("mem:shared:*", count=200):
                    k = key.decode() if isinstance(key, bytes) else key
                    raw = await self._pool._redis.get(key)
                    if raw:
                        try:
                            entry = json.loads(raw)
                            clean_key = k.replace("mem:shared:", "")
                            existing = await session.get(MemorySnapshotRow, clean_key)
                            if existing:
                                existing.value = entry.get("value", "")
                                existing.agent_id = entry.get("agent", "system")
                                existing.updated_at = datetime.utcnow()
                            else:
                                session.add(MemorySnapshotRow(
                                    key=clean_key,
                                    value=entry.get("value", ""),
                                    agent_id=entry.get("agent", "system"),
                                ))
                            count += 1
                        except (json.JSONDecodeError, Exception):
                            continue
                await session.commit()
        except Exception as e:
            log.warning("memory_snapshot_failed", error=str(e))
        return count

    async def _sync_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self._interval)
                count = await self.snapshot_to_db()
                if count > 0:
                    log.debug("memory_synced", keys=count)
        except asyncio.CancelledError:
            # Final sync on shutdown
            await self.snapshot_to_db()
