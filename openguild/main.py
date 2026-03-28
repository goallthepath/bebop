"""OpenGuild — Main application. Wires ALL subsystems together.

Every module is connected. No stubs, no placeholders.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
import yaml
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from openguild.config import settings
from openguild.communication.bus import MessageBus
from openguild.communication.channels import ChannelManager
from openguild.communication.negotiation import NegotiationEngine
from openguild.db import init_db
from openguild.db_repos import AgentRepository, GuildRepository, MissionRepository, TraceRepository, WorldRepository
from openguild.gateway.auth import auth_manager
from openguild.gateway.routes import create_routes
from openguild.gateway.websocket import WebSocketHub
from openguild.guilds.guild import GuildManager
from openguild.memory.pool import SharedMemoryPool
from openguild.memory.persistence import MemoryPersistence
from openguild.models import ChannelType, ContentBlock, Message, GuildConfig, GuildPolicy, MissionConfig
from openguild.models.agent import AgentConfig, AgentEvolution, AgentPermissions, AgentStatus, DNASeed, TrustLevel
from openguild.providers.base import KimiProvider
from openguild.providers.registry import ProviderRegistry
from openguild.runtime.agent import Agent
from openguild.runtime.autonomy import AutonomyDirector
from openguild.runtime.dna import DNAEvolver
from openguild.runtime.efficiency import EfficiencyMonitor
from openguild.runtime.loop import ApprovalManager, RateLimiter
from openguild.runtime.recovery import HealthTracker
from openguild.sandbox.manager import SandboxManager
from openguild.tools.registry import ToolRegistry
from openguild.traces.collector import TraceCollector
from openguild.world.model import WorldModel

log = structlog.get_logger()


class AppState:
    """Central application state — every subsystem wired in."""

    def __init__(self):
        # Communication
        self.bus = MessageBus(settings.redis_url)
        self.ws_hub = WebSocketHub()
        self.channel_manager = ChannelManager()
        self.negotiation_engine = NegotiationEngine()

        # Data
        self.memory = SharedMemoryPool(settings.redis_url)
        self.trace_collector = TraceCollector(persist=True)

        # Runtime
        self.tool_registry = ToolRegistry()
        self.dna_evolver = DNAEvolver()
        self.efficiency_monitor = EfficiencyMonitor()
        self.approval_manager = ApprovalManager()
        self.rate_limiter = RateLimiter()
        self.health_tracker = HealthTracker()
        self.autonomy_director = AutonomyDirector(self)

        # Providers
        self.provider_registry = ProviderRegistry()

        # Domain
        self.guild_manager = GuildManager()
        self.world_model = WorldModel()
        self.sandbox_manager = SandboxManager()
        self.memory_persistence = MemoryPersistence(self.memory, sync_interval=30)

        # DB Repositories
        self.agent_repo = AgentRepository()
        self.guild_repo = GuildRepository()
        self.mission_repo = MissionRepository()
        self.trace_repo = TraceRepository()
        self.world_repo = WorldRepository()

        # State
        self.agents: dict[str, Agent] = {}
        self.missions: dict[str, MissionConfig] = {}
        self.autonomy_artifact_dir = Path("autonomy/generated")
        self.autonomy_artifacts: list[dict] = []

    @property
    def approval_queue(self) -> list[dict]:
        return self.approval_manager.get_all()

    async def startup(self) -> None:
        """Initialize all subsystems."""
        log.info("openguild_starting", port=settings.port)

        # Register health components
        for comp in ["redis", "postgres", "kimi", "bus", "memory", "tools"]:
            self.health_tracker.register(comp)

        # Database
        try:
            # Import all models to register tables before creating them
            import openguild.memory.persistence  # noqa: F401 — registers MemorySnapshotRow
            await init_db()
            self.health_tracker.record_healthy("postgres")
        except Exception as e:
            log.warning("db_init_skipped", error=str(e))
            self.health_tracker.record_error("postgres", str(e))

        # Connect services
        try:
            await self.bus.connect()
            self.health_tracker.record_healthy("bus")
        except Exception as e:
            log.error("bus_connect_failed", error=str(e))
            self.health_tracker.record_error("bus", str(e))

        try:
            await self.memory.connect()
            self.health_tracker.record_healthy("memory")
        except Exception as e:
            log.warning("memory_connect_failed", error=str(e))
            self.health_tracker.record_error("memory", str(e))

        await self.sandbox_manager.start()
        await self.trace_collector.start()

        # Restore memory from cold storage, then start sync
        try:
            restored = await self.memory_persistence.restore_from_db()
            if restored > 0:
                log.info("memory_restored_from_db", keys=restored)
            await self.memory_persistence.start()
        except Exception as e:
            log.warning("memory_persistence_init_failed", error=str(e))

        # Register providers
        if settings.kimi_api_key_configured:
            kimi = KimiProvider(
                api_key=settings.kimi_api_key,
                base_url=settings.effective_kimi_base_url,
            )
            self.provider_registry.register("kimi", kimi, primary=True)
            kimi_health = await kimi.health_check()
            self.provider_registry._health_cache["kimi"] = kimi_health
            if kimi_health.get("status") == "healthy":
                self.health_tracker.record_healthy("kimi")
            else:
                self.health_tracker.record_error("kimi", kimi_health.get("error", "provider_unhealthy"))
        else:
            self.health_tracker.record_error("kimi", "missing_api_key")
            log.warning("provider_skipped_missing_api_key", provider="kimi")

        # Register tools (with world_model for research tool)
        self.tool_registry.register_defaults(memory_pool=self.memory, world_model=self.world_model)
        self.health_tracker.record_healthy("tools")

        # Bridge: bus → WebSocket clients
        self.bus.on_ws_message(self._bus_to_ws)

        # Bridge: bus → channel history
        self.bus.on_ws_message(self._bus_to_channels)

        # Bridge: approvals from bus
        async def on_approval(data):
            if isinstance(data, dict) and "id" in data:
                await self.approval_manager.request(
                    data["id"], data.get("agent_id", ""), data.get("tool", ""),
                    data.get("params", ""), data.get("context", ""),
                )
        await self.bus.subscribe("approvals", on_approval)

        # Set rate limits from config
        self.rate_limiter.set_agent_limit("default", 50000)  # 50k tokens/min default

        # Background: guild formation detection (every 2 min)
        self._guild_cron_task = asyncio.create_task(self._guild_formation_cron())

        # Background: message persistence (bridge bus → DB)
        self._msg_persist_task = asyncio.create_task(self._message_persist_loop())
        await self.autonomy_director.start()

        # Load YAML configs
        self._load_agents()
        self._load_guilds()

        # Start agents
        for agent in self.agents.values():
            await agent.start()
            for channel_id in ("world", "mission", "guild"):
                channel = self.channel_manager.get(channel_id)
                if channel:
                    channel.join(agent.id)

        # Generate auth token and log it
        token = auth_manager.generate_token("commander")
        log.info("openguild_ready",
            agents=len(self.agents),
            guilds=len(self.guild_manager.list_all()),
            tools=len(self.tool_registry.list_tools()),
            auth_token=token,
        )

    async def shutdown(self) -> None:
        """Gracefully shut down everything."""
        # Cancel background tasks
        for task_name in ("_guild_cron_task", "_msg_persist_task"):
            task = getattr(self, task_name, None)
            if task:
                task.cancel()
        await self.autonomy_director.stop()
        await self.memory_persistence.stop()
        for agent in self.agents.values():
            await agent.stop()
        await self.trace_collector.stop()
        await self.sandbox_manager.stop()
        await self.bus.disconnect()
        await self.memory.disconnect()
        for name in list(self.provider_registry._providers.keys()):
            p = self.provider_registry.get(name)
            if p and hasattr(p, "close"):
                await p.close()
        log.info("openguild_stopped")

    async def _guild_formation_cron(self) -> None:
        """Periodically check for emergent guild formation."""
        try:
            while True:
                await asyncio.sleep(120)  # every 2 minutes
                clusters = self.guild_manager.detect_emergent_guilds(min_collaborations=5)
                for cluster in clusters:
                    guild = self.guild_manager.auto_form_guild(cluster)
                    if guild:
                        log.info("emergent_guild_formed", name=guild.name, members=list(cluster))
                        # Persist
                        try:
                            await self.guild_repo.save(guild.model_dump(mode="json"))
                        except Exception as e:
                            log.warning("guild_persist_failed", error=str(e))
                        # Notify via bus
                        await self.bus.publish("world", Message(
                            channel=ChannelType.WORLD,
                            sender_id="system", sender_name="System",
                            blocks=[ContentBlock(
                                type="status",
                                content=f"Emergent guild formed: {guild.name} ({len(cluster)} agents)",
                                sc="#3faa7c",
                            )],
                        ))
        except asyncio.CancelledError:
            pass

    async def _message_persist_loop(self) -> None:
        """Persist messages from channel history to PostgreSQL."""
        from openguild.db_repos import MessageRepository
        msg_repo = MessageRepository()
        seen: set[str] = set()
        try:
            while True:
                await asyncio.sleep(10)  # batch every 10 seconds
                for ch in self.channel_manager._channels.values():
                    for msg in ch.history:
                        if msg.id not in seen:
                            seen.add(msg.id)
                            try:
                                await msg_repo.save(msg.model_dump(mode="json"))
                            except Exception:
                                pass
                # Keep seen set manageable
                if len(seen) > 5000:
                    seen = set(list(seen)[-2000:])
        except asyncio.CancelledError:
            pass

    async def create_agent(self, config: AgentConfig) -> Agent:
        """Create, start, and persist a new agent."""
        provider = self.provider_registry.get(config.provider) or self.provider_registry.get()
        agent = Agent(
            config=config,
            provider=provider,
            bus=self.bus,
            memory=self.memory,
            tools=self.tool_registry,
            traces=self.trace_collector,
            approval_manager=self.approval_manager,
            rate_limiter=self.rate_limiter,
            efficiency_monitor=self.efficiency_monitor,
            dna_evolver=self.dna_evolver,
        )
        self.agents[config.id] = agent
        await agent.start()

        # Register in negotiation engine
        self.negotiation_engine.register_agent(config.id, config.skills)

        # Join guilds
        for guild_id in config.guilds:
            self.guild_manager.join(guild_id, config.id)
        for channel_id in ("world", "mission", "guild"):
            channel = self.channel_manager.get(channel_id)
            if channel:
                channel.join(config.id)

        # Persist to DB
        try:
            await self.agent_repo.save(config.model_dump(mode="json"))
        except Exception as e:
            log.warning("agent_persist_failed", error=str(e))

        return agent

    # ── Internal bridges ──

    async def _bus_to_ws(self, data: dict) -> None:
        await self.ws_hub.broadcast(data)

    async def _bus_to_channels(self, data: dict) -> None:
        channel = data.get("channel", "")
        msg_data = data.get("data", {})
        if "sender_id" in msg_data:
            sender = msg_data["sender_id"]
            try:
                msg = Message(**msg_data)
                self.channel_manager.add_message(channel, msg)
                asyncio.create_task(self.autonomy_director.observe_message(msg))
            except Exception:
                pass
            # Record collaboration for emergent guild detection
            if sender != "commander" and sender != "system":
                ch = self.channel_manager.get(channel)
                if ch:
                    for other_id in ch.members:
                        if other_id != sender and other_id in self.agents:
                            self.guild_manager.record_collaboration(sender, other_id)

    # ── YAML loaders ──

    def _load_agents(self) -> None:
        agent_dir = Path("agents")
        if not agent_dir.exists():
            return
        for f in sorted(agent_dir.glob("*.yaml")):
            try:
                with open(f) as fh:
                    data = yaml.safe_load(fh)
                if not data:
                    continue

                dna_data = data.pop("dna", {})
                trust_data = data.pop("trust", {})
                perms_data = data.pop("permissions", {})
                evo_data = data.pop("evolution", {})

                config = AgentConfig(
                    **data,
                    dna=DNASeed(**dna_data) if dna_data else DNASeed(),
                    trust=TrustLevel(**trust_data) if trust_data else TrustLevel(),
                    permissions=AgentPermissions(**perms_data) if perms_data else AgentPermissions(),
                    evolution=AgentEvolution(**evo_data) if evo_data else AgentEvolution(),
                )

                provider = self.provider_registry.get(config.provider) or self.provider_registry.get()
                if provider:
                    agent = Agent(
                        config=config, provider=provider, bus=self.bus,
                        memory=self.memory, tools=self.tool_registry, traces=self.trace_collector,
                        approval_manager=self.approval_manager, rate_limiter=self.rate_limiter,
                        efficiency_monitor=self.efficiency_monitor, dna_evolver=self.dna_evolver,
                    )
                    self.agents[config.id] = agent
                    self.negotiation_engine.register_agent(config.id, config.skills)
                    log.info("agent_loaded", file=f.name, name=config.name, skills=config.skills)
                else:
                    log.warning("agent_skipped_no_provider", file=f.name)
            except Exception as e:
                log.error("agent_load_error", file=f.name, error=str(e))

    def _load_guilds(self) -> None:
        guild_dir = Path("guilds")
        if not guild_dir.exists():
            return
        for f in sorted(guild_dir.glob("*.yaml")):
            try:
                with open(f) as fh:
                    data = yaml.safe_load(fh)
                if not data:
                    continue
                guild = self.guild_manager.load_from_yaml(data)
                # Add members from agents
                for agent in self.agents.values():
                    if guild.id in agent.config.guilds:
                        self.guild_manager.join(guild.id, agent.id)
                log.info("guild_loaded", file=f.name, name=guild.name, members=len(guild.members))
            except Exception as e:
                log.error("guild_load_error", file=f.name, error=str(e))


# ── Application ──

state = AppState()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await state.startup()
    yield
    await state.shutdown()


app = FastAPI(
    title="OpenGuild",
    version="0.1.0",
    description="Peer-to-peer multi-agent framework with emergent guilds and epistemic world model",
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(create_routes(state))

# ── Static file serving for Bebop UI ──
from fastapi.responses import FileResponse, HTMLResponse
from pathlib import Path as _Path

_frontend_dir = _Path(__file__).parent.parent / "frontend"
_static_fallback = _Path("/app/frontend")  # Docker path


def _resolve_frontend() -> _Path:
    if _frontend_dir.exists():
        return _frontend_dir
    if _static_fallback.exists():
        return _static_fallback
    return _frontend_dir


@app.get("/")
async def serve_index():
    fdir = _resolve_frontend()
    index = fdir / "index.html"
    if index.exists():
        return FileResponse(index, media_type="text/html")
    return HTMLResponse(
        "<h1>OpenGuild</h1><p>Frontend not found. Place index.html in /frontend/</p>"
        "<p>API available at <a href='/api/health'>/api/health</a></p>",
        status_code=200,
    )


@app.get("/static/{filename:path}")
async def serve_static(filename: str):
    fdir = _resolve_frontend()
    filepath = fdir / filename
    if filepath.exists() and filepath.is_file():
        media = "text/javascript"
        if filename.endswith(".jsx"):
            media = "text/babel"
        elif filename.endswith(".css"):
            media = "text/css"
        elif filename.endswith(".html"):
            media = "text/html"
        elif filename.endswith(".js"):
            media = "text/javascript"
        return FileResponse(filepath, media_type=media)
    return HTMLResponse("Not found", status_code=404)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    client_id = f"client_{uuid.uuid4().hex[:8]}"
    conn = await state.ws_hub.connect(ws, client_id)

    async def on_message(cid: str, msg: dict):
        msg_type = msg.get("type", "")

        if msg_type == "chat":
            m = Message(
                channel=ChannelType(msg.get("channel", "world")),
                sender_id="commander", sender_name="Commander",
                blocks=[ContentBlock(type="text", content=msg.get("content", ""))],
            )
            ch = msg.get("channel", "world")
            await state.bus.publish(ch, m)
            state.channel_manager.add_message(ch, m)

        elif msg_type == "invoke":
            agent_id = msg.get("agent_id", "")
            if agent_id in state.agents:
                asyncio.create_task(state.agents[agent_id].run_task(
                    msg.get("task", ""), ChannelType(msg.get("channel", "mission")),
                ))

        elif msg_type == "approval":
            state.approval_manager.resolve(msg.get("request_id", ""), msg.get("approved", False))

        elif msg_type == "subscribe":
            conn.subscriptions = set(msg.get("channels", [])) or {"*"}

        elif msg_type == "ping":
            await conn.send({"type": "pong"})

    await state.ws_hub.listen(conn, on_message)


def main():
    import uvicorn
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(),
        ]
    )
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        reload=False,
    )


if __name__ == "__main__":
    main()
