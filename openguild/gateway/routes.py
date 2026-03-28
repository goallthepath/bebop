"""REST API routes — all endpoints for the OpenGuild system."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from openguild.config import settings
from openguild.models import ChannelType, ContentBlock, Message, GuildConfig, GuildPolicy, MissionConfig, Objective
from openguild.models import WorldEntity, WorldRelationship, WorldFact
from openguild.models.agent import AgentConfig, AgentStatus, DNASeed, TrustLevel, AgentPermissions

if TYPE_CHECKING:
    pass

router = APIRouter(prefix="/api")


# ── Request models ──

class InvokeRequest(BaseModel):
    task: str
    channel: str = "mission"

class ChatRequest(BaseModel):
    content: str
    channel: str = "world"

class CreateAgentRequest(BaseModel):
    name: str
    role: str = ""
    model: str = settings.kimi_public_model_id
    provider: str = "kimi"
    personality: str = ""
    instructions: str = ""
    tools: list[str] = []
    trust_level: int = 5
    budget_limit: float = 5.0
    auto_approve: bool = False
    classified_access: bool = False
    guilds: list[str] = []

class UpdateAgentRequest(BaseModel):
    name: str | None = None
    role: str | None = None
    model: str | None = None
    provider: str | None = None
    personality: str | None = None
    instructions: str | None = None
    tools: list[str] | None = None
    trust_level: int | None = None
    budget_limit: float | None = None
    auto_approve: bool | None = None
    classified_access: bool | None = None
    guilds: list[str] | None = None

class CreateGuildRequest(BaseModel):
    name: str
    description: str = ""
    policy_description: str = ""
    max_budget: float = 10.0
    approval_required: bool = False

class UpdateGuildRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    policy_description: str | None = None
    max_budget: float | None = None
    approval_required: bool | None = None

class CreateMissionRequest(BaseModel):
    name: str
    priority: str = "MED"
    bounty: str = ""
    objectives: list[str] = []

class SandboxSpawnRequest(BaseModel):
    agent_ids: list[str] = []
    mock_external: bool = True
    ttl: int = 3600

class SandboxExecRequest(BaseModel):
    agent_id: str = ""
    command: str = ""

class ApprovalResponse(BaseModel):
    request_id: str
    approved: bool

class WorldResearchRequest(BaseModel):
    topic: str
    raw_data: str
    agent_id: str = "commander"

class WorldQueryRequest(BaseModel):
    query: str
    min_confidence: float = 0.0

class WorldEntityRequest(BaseModel):
    name: str
    entity_type: str = "unknown"
    properties: dict = {}
    confidence: float = 0.5
    sources: list[str] = []
    discovered_by: str = "commander"

class WorldRelationshipRequest(BaseModel):
    entity_a: str
    entity_b: str
    relation_type: str
    confidence: float = 0.5
    evidence: list[str] = []
    discovered_by: str = "commander"

class WorldFactRequest(BaseModel):
    statement: str
    confidence: float = 0.5
    sources: list[str] = []
    agent_id: str = "commander"


def create_routes(app_state) -> APIRouter:
    """Create all routes with access to application state."""
    s = app_state  # shorthand

    def capability_color(kind: str | None) -> str:
        palette = {
            "search": "#67b7ff",
            "browser": "#5cc4c4",
            "analysis": "#9c7bff",
            "research": "#6bd17d",
            "file": "#dfa030",
            "memory": "#ff7a59",
            "introspection": "#67b7ff",
            "system": "#ff5d73",
            "tool": "#5cc4c4",
            "runtime-tool": "#5cc4c4",
            "skill": "#9c7bff",
            "runtime-skill": "#9c7bff",
            "world_model": "#6bd17d",
            "world-model": "#6bd17d",
            "module": "#8f8b99",
            "runtime-module": "#8f8b99",
        }
        key = (kind or "module").lower()
        if key in palette:
            return palette[key]
        for token, color in palette.items():
            if token in key:
                return color
        return "#8f8b99"

    def collect_skills() -> list[dict]:
        skills: dict[str, dict] = {}
        for item in getattr(s, "autonomy_capabilities", []):
            name = item.get("name")
            if not name:
                continue
            assigned_names = [
                s.agents[agent_id].name if agent_id in s.agents else agent_id
                for agent_id in item.get("assigned_agents", [])
            ]
            entry = skills.setdefault(name, {
                "name": name,
                "class": item.get("class") or item.get("kind") or "runtime-skill",
                "color": item.get("color") or capability_color(item.get("class") or item.get("kind")),
                "status": item.get("status", "active"),
                "tested": bool(item.get("tested", False)),
                "runtime_loaded": bool(item.get("runtime_loaded", False)),
                "path": item.get("path", ""),
                "assigned_agents": [],
                "source": "autonomy",
            })
            entry["assigned_agents"] = sorted(set(entry["assigned_agents"]) | set(assigned_names))
            entry["tested"] = entry["tested"] or bool(item.get("tested", False))
            entry["runtime_loaded"] = entry["runtime_loaded"] or bool(item.get("runtime_loaded", False))
            if item.get("status") == "active":
                entry["status"] = "active"
        for agent in s.agents.values():
            for skill in agent.config.skills:
                entry = skills.setdefault(skill, {
                    "name": skill,
                    "class": "agent-skill",
                    "color": capability_color("skill"),
                    "status": "active",
                    "tested": False,
                    "runtime_loaded": False,
                    "path": "",
                    "assigned_agents": [],
                    "source": "agents",
                })
                entry["assigned_agents"] = sorted(set(entry["assigned_agents"]) | {agent.name})
        return list(skills.values())

    # ── Health ──

    @router.get("/health")
    async def health():
        provider_health = await s.provider_registry.health_check_all()
        return {
            "status": "ok",
            "version": "0.1.0",
            "agents": len(s.agents),
            "agents_busy": sum(1 for a in s.agents.values() if a.state.status == AgentStatus.BUSY),
            "agents_suspended": sum(1 for a in s.agents.values() if a.state.status == AgentStatus.SUSPENDED),
            "guilds": len(s.guild_manager.list_all()),
            "tools": len(s.tool_registry.list_tools()),
            "providers": provider_health,
            "ws_clients": s.ws_hub.client_count,
            "world_model": s.world_model.get_stats(),
            "efficiency": s.efficiency_monitor.get_stats(),
            "system_health": s.health_tracker.get_status(),
            "pending_approvals": len(s.approval_manager.get_pending()),
            "circuit_breakers": {a.id: a._circuit.get_status() for a in s.agents.values()},
        }

    # ── Agents ──

    @router.get("/agents")
    async def list_agents():
        return [
            {
                "id": a.id, "name": a.name, "role": a.config.role,
                "color": a.config.color, "avatar": a.config.avatar,
                "status": a.state.status.value, "health": a.state.health,
                "efficiency": round(a.state.efficiency, 3),
                "session_cost": round(a.state.session_cost, 4),
                "session_tokens": a.state.session_tokens,
                "current_task": a.state.current_task,
                "guilds": a.config.guilds, "tools": a.config.tools,
                "trust_level": a.config.trust.level,
                "model": a.config.model, "provider": a.config.provider,
                "personality": a.config.dna.personality,
                "instructions": a.config.instructions,
                "skills": a.config.skills,
                "last_active": a.state.last_active,
                "permissions": a.config.permissions.model_dump(mode="json"),
                "uptime_seconds": a.state.uptime_seconds,
            }
            for a in s.agents.values()
        ]

    @router.get("/agents/{agent_id}")
    async def get_agent(agent_id: str):
        if agent_id not in s.agents:
            raise HTTPException(404, "Agent not found")
        a = s.agents[agent_id]
        return {
            "config": a.config.model_dump(mode="json"),
            "state": a.state.model_dump(mode="json"),
            "evolution": s.dna_evolver.get_evolution_summary(a.config),
        }

    @router.post("/agents")
    async def create_agent(req: CreateAgentRequest):
        config = AgentConfig(
            name=req.name,
            role=req.role,
            model=settings.resolve_kimi_model(req.model),
            provider=req.provider,
            dna=DNASeed(personality=req.personality),
            instructions=req.instructions, tools=req.tools,
            trust=TrustLevel(level=req.trust_level),
            permissions=AgentPermissions(
                budget_limit=req.budget_limit,
                auto_approve=req.auto_approve,
                classified_access=req.classified_access,
            ),
            guilds=req.guilds,
        )
        agent = await s.create_agent(config)
        try:
            await s.agent_repo.save(config.model_dump(mode="json"))
        except Exception:
            pass
        return {"id": agent.id, "name": agent.name, "status": "created"}

    @router.put("/agents/{agent_id}")
    async def update_agent(agent_id: str, req: UpdateAgentRequest):
        if agent_id not in s.agents:
            raise HTTPException(404, "Agent not found")
        a = s.agents[agent_id]
        if req.name is not None: a.config.name = req.name
        if req.role is not None: a.config.role = req.role
        if req.model is not None: a.config.model = settings.resolve_kimi_model(req.model)
        if req.provider is not None: a.config.provider = req.provider
        if req.personality is not None: a.config.dna.personality = req.personality
        if req.instructions is not None: a.config.instructions = req.instructions
        if req.tools is not None: a.config.tools = req.tools
        if req.trust_level is not None: a.config.trust.level = req.trust_level
        if req.budget_limit is not None: a.config.permissions.budget_limit = req.budget_limit
        if req.auto_approve is not None: a.config.permissions.auto_approve = req.auto_approve
        if req.classified_access is not None: a.config.permissions.classified_access = req.classified_access
        if req.guilds is not None: a.config.guilds = req.guilds
        try:
            await s.agent_repo.save(a.config.model_dump(mode="json"))
        except Exception:
            pass
        return {"id": agent_id, "status": "updated"}

    @router.delete("/agents/{agent_id}")
    async def delete_agent(agent_id: str):
        if agent_id not in s.agents:
            raise HTTPException(404, "Agent not found")
        await s.agents[agent_id].stop()
        del s.agents[agent_id]
        try:
            await s.agent_repo.delete(agent_id)
        except Exception:
            pass
        return {"id": agent_id, "status": "deleted"}

    @router.post("/agents/{agent_id}/invoke")
    async def invoke_agent(agent_id: str, req: InvokeRequest):
        if agent_id not in s.agents:
            raise HTTPException(404, "Agent not found")
        agent = s.agents[agent_id]
        if agent.state.status == AgentStatus.SUSPENDED:
            raise HTTPException(400, "Agent suspended — efficiency below threshold")
        asyncio.create_task(agent.run_task(req.task, ChannelType(req.channel)))
        return {"status": "task_queued", "agent": agent_id, "task": req.task}

    @router.post("/agents/{agent_id}/reactivate")
    async def reactivate_agent(agent_id: str):
        if agent_id not in s.agents:
            raise HTTPException(404, "Agent not found")
        s.efficiency_monitor.reactivate(agent_id)
        s.agents[agent_id].state.status = AgentStatus.ONLINE
        return {"id": agent_id, "status": "reactivated"}

    # ── Guilds ──

    @router.get("/guilds")
    async def list_guilds():
        guilds = s.guild_manager.list_all()
        return [
            {
                **g.model_dump(mode="json"),
                "member_count": len(g.members),
                "total_cost": sum(
                    s.agents[mid].state.session_cost
                    for mid in g.members if mid in s.agents
                ),
            }
            for g in guilds
        ]

    @router.post("/guilds")
    async def create_guild(req: CreateGuildRequest):
        config = GuildConfig(
            name=req.name, description=req.description,
            policy=GuildPolicy(
                description=req.policy_description,
                max_budget=req.max_budget,
                approval_required=req.approval_required,
            ),
        )
        g = s.guild_manager.create(config)
        try:
            await s.guild_repo.save(g.model_dump(mode="json"))
        except Exception:
            pass
        return {"id": g.id, "name": g.name, "status": "created"}

    @router.put("/guilds/{guild_id}")
    async def update_guild(guild_id: str, req: UpdateGuildRequest):
        g = s.guild_manager.get(guild_id)
        if not g:
            raise HTTPException(404, "Guild not found")
        updates = {k: v for k, v in req.model_dump().items() if v is not None}
        if "max_budget" in updates:
            g.policy.max_budget = updates.pop("max_budget")
        if "approval_required" in updates:
            g.policy.approval_required = updates.pop("approval_required")
        if "policy_description" in updates:
            g.policy.description = updates.pop("policy_description")
        s.guild_manager.update(guild_id, **updates)
        return {"id": guild_id, "status": "updated"}

    @router.delete("/guilds/{guild_id}")
    async def delete_guild(guild_id: str):
        if not s.guild_manager.delete(guild_id):
            raise HTTPException(404, "Guild not found")
        try:
            await s.guild_repo.delete(guild_id)
        except Exception:
            pass
        return {"id": guild_id, "status": "deleted"}

    @router.post("/guilds/{guild_id}/join/{agent_id}")
    async def guild_join(guild_id: str, agent_id: str):
        if not s.guild_manager.join(guild_id, agent_id):
            raise HTTPException(404, "Guild not found")
        if agent_id in s.agents:
            if guild_id not in s.agents[agent_id].config.guilds:
                s.agents[agent_id].config.guilds.append(guild_id)
        return {"guild": guild_id, "agent": agent_id, "status": "joined"}

    @router.post("/guilds/{guild_id}/leave/{agent_id}")
    async def guild_leave(guild_id: str, agent_id: str):
        s.guild_manager.leave(guild_id, agent_id)
        if agent_id in s.agents and guild_id in s.agents[agent_id].config.guilds:
            s.agents[agent_id].config.guilds.remove(guild_id)
        return {"guild": guild_id, "agent": agent_id, "status": "left"}

    # ── Missions ──

    @router.get("/missions")
    async def list_missions():
        return [m.model_dump(mode="json") for m in s.missions.values()]

    @router.post("/missions")
    async def create_mission(req: CreateMissionRequest):
        mission = MissionConfig(
            name=req.name, priority=req.priority, bounty=req.bounty,
            objectives=[Objective(label=o) for o in req.objectives],
        )
        s.missions[mission.id] = mission
        try:
            await s.mission_repo.save(mission.model_dump(mode="json"))
        except Exception:
            pass
        return {"id": mission.id, "name": mission.name, "status": "created"}

    @router.put("/missions/{mission_id}")
    async def update_mission(mission_id: str, req: dict):
        m = s.missions.get(mission_id)
        if not m:
            raise HTTPException(404, "Mission not found")
        for k, v in req.items():
            if hasattr(m, k):
                setattr(m, k, v)
        try:
            await s.mission_repo.save(m.model_dump(mode="json"))
        except Exception:
            pass
        return {"id": mission_id, "status": "updated"}

    @router.delete("/missions/{mission_id}")
    async def delete_mission(mission_id: str):
        if mission_id not in s.missions:
            raise HTTPException(404, "Mission not found")
        del s.missions[mission_id]
        try:
            await s.mission_repo.delete(mission_id)
        except Exception:
            pass
        return {"id": mission_id, "status": "deleted"}

    # ── Chat ──

    @router.post("/chat")
    async def send_chat(req: ChatRequest):
        msg = Message(
            channel=ChannelType(req.channel),
            sender_id="commander", sender_name="Commander",
            blocks=[ContentBlock(type="text", content=req.content)],
        )
        await s.bus.publish(req.channel, msg)
        ch = s.channel_manager.get(req.channel)
        if not ch or not any(existing.id == msg.id for existing in ch.history):
            s.channel_manager.add_message(req.channel, msg)
        asyncio.create_task(s.autonomy_director.observe_message(msg))
        return {"status": "sent", "channel": req.channel, "id": msg.id}

    @router.get("/chat/{channel}/history")
    async def chat_history(channel: str, limit: int = 50):
        ch = s.channel_manager.get(channel)
        if not ch:
            raise HTTPException(404, "Channel not found")
        return ch.get_recent(limit)

    @router.get("/channels")
    async def list_channels():
        return s.channel_manager.list_channels()

    # ── Tools ──

    @router.get("/tools")
    async def list_tools():
        tools = s.tool_registry.list_tools()
        for t in tools:
            t["assigned_agents"] = [
                a.name for a in s.agents.values() if t["name"] in a.config.tools
            ]
            t["color"] = t.get("color") or capability_color(t.get("category"))
            t["class"] = t.get("category") or "tool"
        return tools

    @router.get("/skills")
    async def list_skills():
        return collect_skills()

    # ── Traces ──

    @router.get("/traces")
    async def get_traces(agent_id: str | None = None, limit: int = 50):
        if agent_id:
            return s.trace_collector.get_by_agent(agent_id, limit)
        return s.trace_collector.get_recent(limit)

    @router.get("/traces/stats")
    async def trace_stats():
        return s.trace_collector.get_stats()

    # ── Efficiency ──

    @router.get("/efficiency")
    async def get_efficiency():
        return {
            "stats": s.efficiency_monitor.get_stats(),
            "rankings": s.efficiency_monitor.get_rankings(),
        }

    # ── Memory ──

    @router.get("/memory/recent")
    async def memory_recent(limit: int = 20):
        return await s.memory.get_recent(limit)

    @router.get("/memory/search")
    async def memory_search(q: str, limit: int = 10):
        return await s.memory.search(q, limit)

    # ── World Model ──

    @router.get("/world")
    async def get_world():
        return {
            "stats": s.world_model.get_stats(),
            "export": s.world_model.export(),
        }

    @router.get("/world/entities")
    async def list_world_entities(entity_type: str | None = None, min_confidence: float = 0.0, limit: int = 100):
        return s.world_model.list_entities(entity_type=entity_type, min_confidence=min_confidence, limit=limit)

    @router.get("/world/entities/{entity_id}")
    async def get_world_entity(entity_id: str, depth: int = 1):
        detail = s.world_model.get_entity_detail(entity_id, depth=depth)
        if detail.get("error"):
            raise HTTPException(404, "Entity not found")
        return detail

    @router.post("/world/entities")
    async def create_world_entity(req: WorldEntityRequest):
        entity = s.world_model.upsert_entity(
            name=req.name,
            entity_type=req.entity_type,
            properties=req.properties,
            confidence=req.confidence,
            sources=req.sources,
            discovered_by=req.discovered_by,
        )
        try:
            await s.world_repo.save_entity(entity)
        except Exception:
            pass
        return entity

    @router.post("/world/entities/{entity_id}/expand")
    async def expand_world_entity(entity_id: str, agent_id: str = "auto"):
        detail = await s.world_model.expand_entity(entity_id, agent_id=agent_id)
        if detail.get("error"):
            raise HTTPException(404, "Entity not found")
        return detail

    @router.get("/world/facts")
    async def list_world_facts(topic: str | None = None, min_confidence: float = 0.0, limit: int = 100):
        return s.world_model.list_facts(topic=topic, min_confidence=min_confidence, limit=limit)

    @router.post("/world/facts")
    async def create_world_fact(req: WorldFactRequest):
        fact = s.world_model.add_fact(
            statement=req.statement,
            confidence=req.confidence,
            sources=req.sources,
            agent_id=req.agent_id,
        )
        try:
            await s.world_repo.save_fact(fact)
        except Exception:
            pass
        return fact

    @router.post("/world/relationships")
    async def create_world_relationship(req: WorldRelationshipRequest):
        relationship = s.world_model.connect_entities(
            entity_a=req.entity_a,
            entity_b=req.entity_b,
            relation_type=req.relation_type,
            confidence=req.confidence,
            evidence=req.evidence,
            discovered_by=req.discovered_by,
        )
        try:
            await s.world_repo.save_relationship(relationship)
        except Exception:
            pass
        return relationship

    @router.post("/world/query")
    async def world_query(req: WorldQueryRequest):
        return await s.world_model.query(req.query, req.min_confidence)

    @router.post("/world/research")
    async def world_research(req: WorldResearchRequest):
        return await s.world_model.research.process_research(req.agent_id, req.topic, req.raw_data)

    @router.get("/world/contradictions")
    async def world_contradictions():
        return s.world_model.kg.get_contradictions()

    # ── Sandbox ──

    @router.get("/sandbox")
    async def list_sandboxes():
        return s.sandbox_manager.list_all()

    @router.post("/sandbox/spawn")
    async def sandbox_spawn(req: SandboxSpawnRequest):
        configs = [s.agents[aid].config for aid in req.agent_ids if aid in s.agents]
        if not configs and req.agent_ids:
            raise HTTPException(404, "No valid agents found")
        if not configs:
            configs = [a.config for a in list(s.agents.values())[:2]]
        instance = await s.sandbox_manager.spawn(
            agent_configs=configs, mock_external=req.mock_external, ttl=req.ttl,
        )
        return instance.to_dict()

    @router.post("/sandbox/{sandbox_id}/exec")
    async def sandbox_exec(sandbox_id: str, req: SandboxExecRequest):
        result = await s.sandbox_manager.exec_in_sandbox(sandbox_id, req.agent_id, req.command)
        return result

    @router.delete("/sandbox/{sandbox_id}")
    async def sandbox_destroy(sandbox_id: str):
        if not await s.sandbox_manager.destroy(sandbox_id):
            raise HTTPException(404, "Sandbox not found")
        return {"id": sandbox_id, "status": "destroyed"}

    # ── Approvals ──

    @router.get("/approvals")
    async def list_approvals():
        return s.approval_manager.get_pending()

    @router.get("/approvals/all")
    async def list_all_approvals():
        return s.approval_manager.get_all()

    @router.post("/approvals/{request_id}")
    async def respond_approval(request_id: str, req: ApprovalResponse):
        if s.approval_manager.resolve(request_id, req.approved):
            return {"id": request_id, "status": "approved" if req.approved else "denied"}
        raise HTTPException(404, "Approval request not found")

    # ── Negotiation ──

    @router.get("/negotiations")
    async def list_negotiations(limit: int = 20):
        return s.negotiation_engine.get_history(limit)

    @router.get("/autonomy/artifacts")
    async def list_autonomy_artifacts(limit: int = 50):
        return list(reversed(s.autonomy_artifacts[-limit:]))

    # ── Providers ──

    @router.get("/providers")
    async def list_providers():
        providers = s.provider_registry.list_providers()
        for provider in providers:
            if provider["name"] == "kimi":
                provider["base_url"] = settings.kimi_public_base_url
                provider["resolved_base_url"] = settings.effective_kimi_base_url
                provider["default_model"] = settings.kimi_public_model_id
                provider["resolved_model"] = settings.effective_kimi_default_model
                provider["api_flavor"] = "anthropic-messages" if settings.uses_kimi_code_api else "openai-chat-completions"
                provider["configured"] = settings.kimi_api_key_configured
        return providers

    @router.post("/providers/health")
    async def check_providers():
        return await s.provider_registry.health_check_all()

    @router.get("/config")
    async def get_config():
        return {
            "auth": {
                "profiles": {
                    "kimi:default": {
                        "provider": "kimi",
                        "mode": "api_key",
                    },
                    "mistral:default": {
                        "provider": "mistral",
                        "mode": "api_key",
                    },
                },
            },
            "models": {
                "mode": "merge",
                "providers": {
                    "kimi": {
                        "baseUrl": settings.kimi_public_base_url,
                        "api": "anthropic-messages" if settings.uses_kimi_code_api else "openai-chat-completions",
                        "defaultModel": settings.kimi_public_model_id,
                        "resolvedBaseUrl": settings.effective_kimi_base_url,
                        "resolvedModel": settings.effective_kimi_default_model,
                        "models": [
                            {
                                "id": settings.kimi_public_model_id,
                                "name": "Kimi Code" if settings.uses_kimi_code_api else settings.effective_kimi_default_model,
                                "reasoning": settings.uses_kimi_code_api,
                                "input": ["text", "image"],
                                "cost": {
                                    "input": 0,
                                    "output": 0,
                                    "cacheRead": 0,
                                    "cacheWrite": 0,
                                },
                                "contextWindow": 262144 if settings.uses_kimi_code_api else 128000,
                                "maxTokens": 32768 if settings.uses_kimi_code_api else 8192,
                            }
                        ],
                        "configured": settings.kimi_api_key_configured,
                    }
                },
            },
            "runtime": {
                "apiBaseUrl": "/api",
                "wsPath": "/ws",
            },
        }

    return router
