from types import SimpleNamespace
from pathlib import Path

import pytest

from openguild.db import MissionRow
from openguild.db_repos import MissionRepository
from openguild.communication.channels import Channel, ChannelManager
from openguild.memory.pool import SharedMemoryPool
from openguild.models import ChannelType, ContentBlock, Message
from openguild.models.agent import AgentConfig, AgentState, AgentStatus
from openguild.runtime.autonomy import AutonomyDirector
from openguild.runtime.loop import AgentAutoLoop
from openguild.tools.registry import ToolRegistry


class DummyBus:
    def __init__(self):
        self.published = []

    async def publish(self, channel, message):
        self.published.append((channel, message))


class DummyMemory:
    def __init__(self):
        self.writes = []

    async def set(self, key, value, agent_id=None):
        self.writes.append((key, value, agent_id))


class DummyMissionRepo:
    def __init__(self):
        self.saved = []

    async def save(self, data):
        self.saved.append(data)


class DummyWorldRepo:
    def __init__(self):
        self.entities = []
        self.relationships = []
        self.facts = []

    async def save_entity(self, data):
        self.entities.append(data)

    async def save_relationship(self, data):
        self.relationships.append(data)

    async def save_fact(self, data):
        self.facts.append(data)


class DummyGuildManager:
    def list_all(self):
        return []


class DummyNegotiation:
    def negotiate_round_robin(self, task, agents, task_tags=None):
        winner = agents[0] if agents else None
        return SimpleNamespace(winner=winner)


class DummyWorldModel:
    def __init__(self):
        self._export = {"entities": [], "relationships": [], "facts": []}
        self._entities_by_name = {}
        self._relationship_keys = {}
        self._entity_counter = 0
        self._relationship_counter = 0
        self._fact_counter = 0

    def export(self):
        return self._export

    def upsert_entity(self, name, entity_type="unknown", properties=None, confidence=0.5, sources=None, discovered_by="commander"):
        key = name.lower()
        if key in self._entities_by_name:
            return self._entities_by_name[key]
        self._entity_counter += 1
        entity = {
            "id": f"ent-{self._entity_counter}",
            "name": name,
            "entity_type": entity_type,
            "properties": properties or {},
            "confidence": confidence,
            "sources": sources or [],
            "discovered_by": discovered_by,
        }
        self._entities_by_name[key] = entity
        self._export["entities"].append(entity)
        return entity

    def connect_entities(self, entity_a, entity_b, relation_type, confidence=0.5, evidence=None, discovered_by="commander"):
        key = (entity_a, entity_b, relation_type)
        if key in self._relationship_keys:
            return self._relationship_keys[key]
        self._relationship_counter += 1
        relationship = {
            "id": f"rel-{self._relationship_counter}",
            "entity_a": entity_a,
            "entity_b": entity_b,
            "relation_type": relation_type,
            "confidence": confidence,
            "evidence": evidence or [],
            "discovered_by": discovered_by,
        }
        self._relationship_keys[key] = relationship
        self._export["relationships"].append(relationship)
        return relationship

    def add_fact(self, statement, confidence=0.5, sources=None, agent_id="commander"):
        self._fact_counter += 1
        fact = {
            "id": f"fact-{self._fact_counter}",
            "statement": statement,
            "confidence": confidence,
            "sources": sources or [],
            "agent_id": agent_id,
        }
        self._export["facts"].append(fact)
        return fact


class DummyToolRegistry:
    def __init__(self, world_model):
        self.world_model = world_model
        self.calls = []
        self.runtime_artifacts = []

    async def execute(self, name, params):
        self.calls.append((name, params))
        self.world_model.upsert_entity("Signal", entity_type="concept", confidence=0.5, discovered_by=params.get("agent_id", "auto"))
        self.world_model.add_fact(
            "Signal appears in live telemetry",
            confidence=0.4,
            agent_id=params.get("agent_id", "auto"),
        )
        return "[research] Completed research on live telemetry."

    def register_runtime_artifact(self, path, capability_name, capability_kind):
        self.runtime_artifacts.append((path, capability_name, capability_kind))
        return {
            "loaded": capability_kind != "tool",
            "name": capability_name,
            "color": "#5cc4c4",
            "summary": "Dummy runtime integration",
        }

    def has(self, name):
        return any(item[1] == name for item in self.runtime_artifacts)


class DummyAgent:
    def __init__(self, agent_id, name, tools, skills):
        self.id = agent_id
        self.name = name
        self.config = AgentConfig(
            id=agent_id,
            name=name,
            role="Analyst",
            tools=tools,
            skills=skills,
            guilds=["bebop"],
        )
        self.state = AgentState(agent_id=agent_id, status=AgentStatus.ONLINE)
        self.calls = []

    async def run_task(self, task, channel, allow_tools=True):
        self.calls.append((task, channel, allow_tools))
        if "Return a compact but real implementation artifact." in task:
            return Message(
                channel=channel,
                sender_id=self.id,
                sender_name=self.name,
                blocks=[ContentBlock(
                    type="text",
                    content=(
                        "FILE: generated/auto_context_tool.py\n"
                        "```python\n"
                        "def improve_context_router(messages):\n"
                        "    return [m for m in messages if m]\n"
                        "```\n"
                        "SUMMARY: Adds a minimal context-routing helper for autonomous follow-up work."
                    ),
                )],
                tokens=96,
                model="kimi-for-coding",
            )
        return Message(
            channel=channel,
            sender_id=self.id,
            sender_name=self.name,
            blocks=[ContentBlock(
                type="text",
                content=(
                    f"{self.name} handled it.\n"
                    "Finding: live context was incorporated.\n"
                    "Confidence: medium.\n"
                    "Next team task: verify cache integrity."
                ),
            )],
            tokens=42,
            model="kimi-for-coding",
        )


class DummyState:
    def __init__(self, artifact_dir=None):
        self.bus = DummyBus()
        self.memory = DummyMemory()
        self.mission_repo = DummyMissionRepo()
        self.world_repo = DummyWorldRepo()
        self.guild_manager = DummyGuildManager()
        self.negotiation_engine = DummyNegotiation()
        self.world_model = DummyWorldModel()
        self.tool_registry = DummyToolRegistry(self.world_model)
        self.channel_manager = ChannelManager()
        self.autonomy_artifact_dir = artifact_dir or Path("autonomy/generated-tests")
        self.autonomy_artifacts = []
        self.agents = {
            "spike": DummyAgent("spike", "Spike", ["research", "web_search", "analyze"], ["investigation", "signals"]),
            "jet": DummyAgent("jet", "Jet", ["analyze"], ["strategy", "review"]),
        }
        self.missions = {}


@pytest.mark.asyncio
async def test_autonomy_director_runs_assignment_review_and_world_seed():
    state = DummyState()
    director = AutonomyDirector(state, interval_seconds=1)

    await director.run_cycle()

    assert state.missions
    mission = next(iter(state.missions.values()))
    assert mission.status == "active"
    assert any(objective.status == "done" for objective in mission.objectives)
    assert all(objective.expected_output for objective in mission.objectives[:3])
    assert state.agents["spike"].calls
    assert state.agents["jet"].calls
    assert all(call[2] is False for call in state.agents["spike"].calls)
    assert all(call[2] is False for call in state.agents["jet"].calls)
    assert state.tool_registry.calls[0][0] == "research"
    assert any(entity["name"] == "Signal" for entity in state.world_repo.entities)
    assert any("live telemetry" in fact["statement"] for fact in state.world_repo.facts)
    assert any(channel == "mission" for channel, _ in state.bus.published)
    assert state.memory.writes


@pytest.mark.asyncio
async def test_autonomy_observes_commander_request_and_generates_artifact(tmp_path):
    state = DummyState(artifact_dir=tmp_path / "autonomy-generated")
    director = AutonomyDirector(state, interval_seconds=1)
    message = Message(
        channel=ChannelType.MAIN,
        sender_id="commander",
        sender_name="Commander",
        blocks=[ContentBlock(
            type="text",
            content="Agents should answer using chat context, detect system limitations, and implement a new tool in code.",
        )],
    )
    state.channel_manager.add_message("main", message)

    await director.observe_message(message)

    assert state.missions
    mission = max(state.missions.values(), key=lambda item: item.created_at)
    labels = [objective.label for objective in mission.objectives]
    assert any(label == "Answer the commander request" for label in labels)
    assert any(objective.expected_output for objective in mission.objectives)
    assert state.autonomy_artifacts
    artifact_path = Path(state.autonomy_artifacts[0]["path"])
    assert artifact_path.exists()
    assert artifact_path.read_text(encoding="utf-8").startswith("def improve_context_router")
    assert any(key.startswith("artifact:") for key, _, _ in state.memory.writes)
    assert state.autonomy_capabilities


@pytest.mark.asyncio
async def test_autonomy_observes_agent_message_and_creates_followup_tasks(tmp_path):
    state = DummyState(artifact_dir=tmp_path / "autonomy-generated")
    director = AutonomyDirector(state, interval_seconds=1)
    await director._ensure_active_mission()
    message = Message(
        channel=ChannelType.WORLD,
        sender_id="spike",
        sender_name="Spike",
        blocks=[ContentBlock(
            type="text",
            content=(
                "The chat context is not working correctly.\n"
                "Next task for team: add structured world-model editing.\n"
                "We need a new tool to inspect conversation memory."
            ),
        )],
    )
    state.channel_manager.add_message("world", message)

    await director.observe_message(message)

    mission = max(state.missions.values(), key=lambda item: item.created_at)
    labels = [objective.label for objective in mission.objectives]
    assert any("Update world model state" in label or "Build an interactive world-model flow" in label for label in labels)
    assert any(label.startswith("Fix") or "chat context" in label.lower() for label in labels)
    assert any(entity["name"] == "Spike" for entity in state.world_repo.entities)
    assert any("chat context" in fact["statement"].lower() for fact in state.world_repo.facts)


@pytest.mark.asyncio
async def test_autonomy_routes_single_chat_speaker_for_commander_message():
    state = DummyState()
    director = AutonomyDirector(state, interval_seconds=1)
    message = Message(
        channel=ChannelType.MAIN,
        sender_id="commander",
        sender_name="Commander",
        blocks=[ContentBlock(type="text", content="Answer using the current chat context and make one decision.")],
    )

    await director.observe_message(message)

    total_calls = sum(len(agent.calls) for agent in state.agents.values())
    assert total_calls == 1
    channel = state.channel_manager.get("main")
    assert channel is None or channel.metadata.get("last_speaker_id") in state.agents


@pytest.mark.asyncio
async def test_auto_loop_does_not_free_fire_chat_responses():
    agent = DummyAgent("spike", "Spike", ["research"], ["signals"])
    loop = AgentAutoLoop(agent)

    await loop._handle_message({
        "channel": "world",
        "sender_id": "commander",
        "sender_name": "Commander",
        "blocks": [{"type": "text", "content": "Spike, answer now with a plan."}],
    })

    assert agent.calls == []


def test_channel_tracks_members_from_messages():
    channel = Channel("world", ChannelType.WORLD)
    message = Message(channel=ChannelType.WORLD, sender_id="spike", sender_name="Spike")

    channel.add_message(message)

    assert "spike" in channel.members
    assert channel.message_count == 1


class FakeRedis:
    def __init__(self):
        self.set_calls = []
        self.zadd_calls = []
        self.trim_calls = []

    async def set(self, key, value):
        self.set_calls.append((key, value))

    async def zadd(self, key, mapping):
        self.zadd_calls.append((key, mapping))

    async def zremrangebyrank(self, key, start, stop):
        self.trim_calls.append((key, start, stop))


@pytest.mark.asyncio
async def test_shared_memory_set_uses_dict_mapping_for_recent_index():
    pool = SharedMemoryPool("redis://unused")
    fake_redis = FakeRedis()
    pool._redis = fake_redis

    await pool.set("world:auto", "signal acquired", agent_id="spike")

    assert fake_redis.set_calls
    assert fake_redis.zadd_calls
    zset_key, mapping = fake_redis.zadd_calls[0]
    assert zset_key == "mem:recent"
    assert isinstance(mapping, dict)
    member = next(iter(mapping))
    assert member.startswith("spike:world:auto=signal acquired")


def test_repository_normalizes_datetime_payloads():
    repo = MissionRepository()

    normalized = repo._normalize_payload(MissionRow, {
        "id": "mission-1",
        "name": "Autonomy",
        "created_at": "2026-03-28T15:00:00",
    })

    assert normalized["id"] == "mission-1"
    assert normalized["created_at"].isoformat() == "2026-03-28T15:00:00"


def test_auto_loop_prioritizes_urgent_mentions():
    agent = DummyAgent("spike", "Spike", ["research"], ["signals"])
    loop = AgentAutoLoop(agent)

    urgent = loop._message_priority("urgent bug in the world model, spike", "Commander", is_mentioned=True, is_broadcast=False)
    casual = loop._message_priority("interesting side note", "Jet", is_mentioned=False, is_broadcast=False)
    urgent_delay = loop._response_delay(urgent, loop._role_fit_score(
        is_mentioned=True,
        is_relevant=True,
        is_tool_relevant=False,
        is_role_relevant=False,
    ), True)
    casual_delay = loop._response_delay(casual, loop._role_fit_score(
        is_mentioned=False,
        is_relevant=False,
        is_tool_relevant=False,
        is_role_relevant=False,
    ), False)

    assert urgent > casual
    assert urgent_delay < casual_delay


def test_tool_registry_hot_loads_runtime_execute_module(tmp_path):
    registry = ToolRegistry()
    artifact = tmp_path / "runtime_echo.py"
    artifact.write_text(
        "TOOL_SPEC = {\n"
        "    'name': 'runtime_echo',\n"
        "    'description': 'Echoes payloads',\n"
        "    'parameters': {'type': 'object', 'properties': {'value': {'type': 'string'}}},\n"
        "    'category': 'tool',\n"
        "}\n\n"
        "async def execute(params):\n"
        "    return params.get('value', 'missing')\n",
        encoding="utf-8",
    )

    result = registry.register_runtime_artifact(str(artifact), "runtime_echo", "tool")

    assert result["loaded"] is True
    assert registry.has("runtime_echo")
    tool = next(item for item in registry.list_tools() if item["name"] == "runtime_echo")
    assert tool["runtime_loaded"] is True
