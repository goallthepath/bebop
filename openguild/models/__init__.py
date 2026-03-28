"""All data models for OpenGuild."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


# ── Messages ──

class ChannelType(str, Enum):
    WORLD = "world"
    MISSION = "mission"
    GUILD = "guild"
    MAIN = "main"
    P2P = "p2p"  # direct agent-to-agent


class ContentBlock(BaseModel):
    type: str  # text, tool_call, thinking, code, file, status, streaming
    content: str | None = None
    tool: str | None = None
    params: str | dict | None = None
    result: str | None = None
    duration: str | None = None
    status: str | None = None
    lang: str | None = None
    name: str | None = None
    size: str | None = None
    sc: str | None = None  # status color


class Message(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:12])
    channel: ChannelType
    sender_id: str
    sender_name: str
    blocks: list[ContentBlock] = Field(default_factory=list)
    guild_id: str | None = None
    reply_to: str | None = None
    reference: str | None = None
    reactions: list[str] = Field(default_factory=list)
    pinned: bool = False
    tokens: int | None = None
    model: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ── Guilds ──

class GuildPolicy(BaseModel):
    description: str = ""
    max_budget: float = 10.0
    approval_required: bool = False
    auto_formation: bool = True  # can this guild self-form?


class GuildConfig(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str
    avatar: str = "⭐"
    color: str = "#5cc4c4"
    description: str = ""
    policy: GuildPolicy = Field(default_factory=GuildPolicy)
    members: list[str] = Field(default_factory=list)  # agent IDs
    created_by: str = "system"  # "system", "admin", "emergent"
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ── Missions ──

class ObjectiveStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    DONE = "done"
    FAILED = "failed"


class Objective(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    label: str
    expected_output: str | None = None
    status: ObjectiveStatus = ObjectiveStatus.PENDING
    assigned_to: str | None = None
    progress: int | None = None  # 0-100


class MissionConfig(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str
    priority: str = "MED"  # HIGH, MED, LOW
    bounty: str = ""
    status: str = "planned"  # active, planned, completed
    objectives: list[Objective] = Field(default_factory=list)
    assigned_agents: list[str] = Field(default_factory=list)
    assigned_guilds: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ── Traces ──

class ToolCallTrace(BaseModel):
    tool: str
    params: str | dict
    result: str | None = None
    duration_ms: int = 0
    approved: bool = True


class TraceRecord(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent_id: str
    guild_id: str | None = None
    channel: str | None = None

    # LLM
    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0
    cost_usd: float = 0.0

    # Context
    tools_called: list[ToolCallTrace] = Field(default_factory=list)
    memory_reads: list[str] = Field(default_factory=list)
    memory_writes: list[str] = Field(default_factory=list)

    # Decision
    task: str = ""
    reasoning: str | None = None
    action: str = ""
    result: str = ""

    # Evaluation
    quality_score: float | None = None
    efficiency: float | None = None

    # Negotiation
    negotiation_type: str | None = None  # consensus/auction/round-robin
    negotiation_peers: list[str] = Field(default_factory=list)
    negotiation_outcome: str | None = None


# ── World Model ──

class WorldEntity(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:12])
    entity_type: str  # person, organization, location, event, concept
    name: str
    properties: dict = Field(default_factory=dict)
    confidence: float = 0.5  # 0-1
    sources: list[str] = Field(default_factory=list)
    discovered_by: str = ""  # agent_id
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class WorldRelationship(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:12])
    entity_a: str
    entity_b: str
    relation_type: str  # "works_for", "located_at", "connected_to", etc.
    confidence: float = 0.5
    evidence: list[str] = Field(default_factory=list)
    discovered_by: str = ""


class WorldFact(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:12])
    statement: str
    confidence: float = 0.5
    sources: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)  # IDs of contradicting facts
    agent_id: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ── Approval Queue ──

class ApprovalRequest(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    agent_id: str
    action: str  # "exec: decrypt_channel()"
    tool: str
    params: str | dict
    risk_level: str = "medium"  # low, medium, high, critical
    context: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    status: str = "pending"  # pending, approved, denied, expired
    decided_at: datetime | None = None
