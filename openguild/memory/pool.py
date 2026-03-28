"""Shared Memory Pool — Redis-backed, all agents read/write."""

from __future__ import annotations

import json
from datetime import datetime

import redis.asyncio as aioredis
import structlog

log = structlog.get_logger()


class SharedMemoryPool:
    """All agents share one memory pool. No silos.

    Keys:
        mem:shared:{key}     — shared knowledge
        mem:agent:{id}:{key} — agent-specific memory
        mem:recent            — sorted set of recent writes (for perceive step)
    """

    def __init__(self, redis_url: str):
        self._redis: aioredis.Redis | None = None
        self._redis_url = redis_url

    async def connect(self) -> None:
        self._redis = aioredis.from_url(self._redis_url)
        log.info("memory_pool_connected")

    async def disconnect(self) -> None:
        if self._redis:
            await self._redis.close()

    async def set(self, key: str, value: str, agent_id: str = "system") -> None:
        """Write to shared memory."""
        if not self._redis:
            return
        text_value = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        entry = json.dumps({"value": text_value, "agent": agent_id, "at": datetime.utcnow().isoformat()})
        recent_member = f"{agent_id}:{key}={text_value[:100]}"
        await self._redis.set(f"mem:shared:{key}", entry)
        await self._redis.zadd("mem:recent", {recent_member: datetime.utcnow().timestamp()})
        await self._redis.zremrangebyrank("mem:recent", 0, -101)  # keep last 100

    async def get(self, key: str) -> str | None:
        """Read from shared memory."""
        if not self._redis:
            return None
        raw = await self._redis.get(f"mem:shared:{key}")
        if raw:
            return json.loads(raw).get("value")
        return None

    async def get_recent(self, limit: int = 20) -> list[str]:
        """Get most recent memory writes (for agent perceive step)."""
        if not self._redis:
            return []
        items = await self._redis.zrevrange("mem:recent", 0, limit - 1)
        return [item.decode() if isinstance(item, bytes) else item for item in items]

    async def set_agent(self, agent_id: str, key: str, value: str) -> None:
        """Write to agent-specific memory."""
        if not self._redis:
            return
        await self._redis.set(f"mem:agent:{agent_id}:{key}", value)

    async def get_agent(self, agent_id: str, limit: int = 10) -> list[str]:
        """Get agent-specific memory keys."""
        if not self._redis:
            return []
        keys = []
        async for key in self._redis.scan_iter(f"mem:agent:{agent_id}:*", count=limit):
            k = key.decode() if isinstance(key, bytes) else key
            keys.append(k.split(":")[-1])
        return keys[:limit]

    async def search(self, query: str, limit: int = 10) -> list[dict]:
        """Simple keyword search across shared memory."""
        if not self._redis:
            return []
        results = []
        async for key in self._redis.scan_iter("mem:shared:*", count=100):
            raw = await self._redis.get(key)
            if raw:
                entry = json.loads(raw)
                if query.lower() in entry.get("value", "").lower():
                    k = key.decode() if isinstance(key, bytes) else key
                    results.append({"key": k.replace("mem:shared:", ""), **entry})
                    if len(results) >= limit:
                        break
        return results

    async def flush(self) -> None:
        """Clear all memory (used for sandbox reset)."""
        if not self._redis:
            return
        async for key in self._redis.scan_iter("mem:*"):
            await self._redis.delete(key)
        log.info("memory_pool_flushed")
