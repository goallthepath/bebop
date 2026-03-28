"""Sandbox — identical copy of the runtime, fully isolated.

Shadow agents have the same DNA but:
- Separate Redis instance (no shared state with main)
- Separate memory pool
- Tool calls can be mocked
- No cost tracking against main budget
- All messages prefixed with [SANDBOX]
"""

from __future__ import annotations

import asyncio
import uuid
from copy import deepcopy
from datetime import datetime, timedelta

import structlog

from openguild.config import settings
from openguild.memory.pool import SharedMemoryPool
from openguild.models.agent import AgentConfig, AgentStatus

log = structlog.get_logger()


class SandboxInstance:
    """A single isolated sandbox environment."""

    def __init__(self, sandbox_id: str, redis_url: str, ttl: int):
        self.id = sandbox_id
        self.memory = SharedMemoryPool(redis_url)
        self.shadow_agents: dict[str, AgentConfig] = {}
        self.log: list[dict] = []
        self.created_at = datetime.utcnow()
        self.ttl = ttl
        self.active = True
        self._mock_mode = True
        self._total_tokens = 0
        self._total_cost = 0.0

    @property
    def expires_at(self) -> datetime:
        return self.created_at + timedelta(seconds=self.ttl)

    @property
    def is_expired(self) -> bool:
        return datetime.utcnow() > self.expires_at

    def add_log(self, source: str, message: str) -> None:
        self.log.append({
            "timestamp": datetime.utcnow().isoformat(),
            "source": source,
            "message": message,
        })

    async def connect(self) -> None:
        await self.memory.connect()
        self.add_log("sandbox", f"Environment {self.id} initialized")
        self.add_log("sandbox", f"TTL: {self.ttl}s | Mock: {self._mock_mode}")

    async def disconnect(self) -> None:
        await self.memory.flush()
        await self.memory.disconnect()
        self.active = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "active": self.active,
            "shadow_agents": list(self.shadow_agents.keys()),
            "log_entries": len(self.log),
            "total_tokens": self._total_tokens,
            "total_cost": round(self._total_cost, 4),
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "is_expired": self.is_expired,
        }


class SandboxManager:
    """Manages sandbox instances — spawn, destroy, isolate."""

    def __init__(self, sandbox_redis_url: str | None = None):
        self._redis_url = sandbox_redis_url or settings.redis_sandbox_url
        self._instances: dict[str, SandboxInstance] = {}
        self._max_instances = settings.sandbox_max_instances
        self._cleanup_task: asyncio.Task | None = None

    async def start(self) -> None:
        """Start the sandbox manager with periodic cleanup."""
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        log.info("sandbox_manager_started")

    async def stop(self) -> None:
        if self._cleanup_task:
            self._cleanup_task.cancel()
        for sb in list(self._instances.values()):
            await self.destroy(sb.id)
        log.info("sandbox_manager_stopped")

    async def spawn(
        self,
        agent_configs: list[AgentConfig],
        snapshot_memory: bool = False,
        mock_external: bool = True,
        ttl: int | None = None,
    ) -> SandboxInstance:
        """Spawn a new sandbox with shadow agents."""
        if len(self._instances) >= self._max_instances:
            # Kill oldest
            oldest = min(self._instances.values(), key=lambda s: s.created_at)
            await self.destroy(oldest.id)

        sandbox_id = f"sb_{uuid.uuid4().hex[:8]}"
        instance = SandboxInstance(
            sandbox_id=sandbox_id,
            redis_url=self._redis_url,
            ttl=ttl or settings.sandbox_ttl,
        )
        instance._mock_mode = mock_external
        await instance.connect()

        # Create shadow agents
        for config in agent_configs:
            shadow = self._create_shadow(config)
            instance.shadow_agents[shadow.id] = shadow
            instance.add_log("sandbox", f"Shadow agent loaded: {shadow.name} ({shadow.model})")

        instance.add_log("sandbox", f"All {len(agent_configs)} shadow agents ready")
        instance.add_log("sandbox", f"Tools: {'mocked' if mock_external else 'live'} | Memory: {'clean' if not snapshot_memory else 'snapshot'}")

        self._instances[sandbox_id] = instance
        log.info("sandbox_spawned", id=sandbox_id, agents=len(agent_configs), mock=mock_external)
        return instance

    async def destroy(self, sandbox_id: str) -> bool:
        """Tear down a sandbox instance."""
        instance = self._instances.get(sandbox_id)
        if not instance:
            return False
        await instance.disconnect()
        del self._instances[sandbox_id]
        log.info("sandbox_destroyed", id=sandbox_id)
        return True

    async def exec_in_sandbox(self, sandbox_id: str, agent_id: str, command: str) -> dict:
        """Execute a command in a sandbox."""
        instance = self._instances.get(sandbox_id)
        if not instance or not instance.active:
            return {"error": "sandbox_not_found"}

        if instance.is_expired:
            await self.destroy(sandbox_id)
            return {"error": "sandbox_expired"}

        shadow = instance.shadow_agents.get(agent_id)
        if not shadow:
            # Try finding by name
            shadow = next((a for a in instance.shadow_agents.values() if a.name.lower() in command.lower()), None)

        instance.add_log("user", f"$ {command}")

        if shadow:
            # Simulate agent response
            response = f"[{shadow.name}-shadow] Processing: {command}\n"
            if instance._mock_mode:
                response += f"[{shadow.name}-shadow] (mocked) Tool calls simulated\n"
            response += f"[{shadow.name}-shadow] Done. No side effects."
            instance.add_log(f"{shadow.name}-shadow", response)
            return {"output": response, "agent": shadow.name, "mocked": instance._mock_mode}
        else:
            instance.add_log("sandbox", f"Command received: {command}")
            return {"output": f"[sandbox] Executed: {command}", "mocked": instance._mock_mode}

    def get(self, sandbox_id: str) -> SandboxInstance | None:
        return self._instances.get(sandbox_id)

    def list_all(self) -> list[dict]:
        return [sb.to_dict() for sb in self._instances.values()]

    def _create_shadow(self, config: AgentConfig) -> AgentConfig:
        """Create a shadow copy of an agent config."""
        shadow = deepcopy(config)
        shadow.id = f"shadow_{config.id}"
        shadow.status = AgentStatus.ONLINE
        shadow.current_task = None
        shadow.evolution.total_interactions = 0
        shadow.evolution.total_cost = 0.0
        shadow.evolution.total_tokens = 0
        return shadow

    async def _cleanup_loop(self) -> None:
        """Periodically clean up expired sandboxes."""
        try:
            while True:
                await asyncio.sleep(60)
                expired = [sid for sid, sb in self._instances.items() if sb.is_expired]
                for sid in expired:
                    await self.destroy(sid)
                    log.info("sandbox_expired_cleanup", id=sid)
        except asyncio.CancelledError:
            pass
