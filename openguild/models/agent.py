"""Agent data models — DNA-Seed, state, and evolution."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from openguild.config import settings


class AgentStatus(str, Enum):
    ONLINE = "online"
    BUSY = "busy"
    IDLE = "idle"
    SUSPENDED = "suspended"
    ERROR = "error"


class TrustLevel(BaseModel):
    """Configurable trust: 0 = needs approval for everything, 10 = full autonomy."""

    level: int = Field(default=5, ge=0, le=10)
    override_tools: dict[str, int] = Field(default_factory=dict)  # tool_name → required trust

    def can_execute(self, tool: str) -> bool:
        required = self.override_tools.get(tool, 5)
        return self.level >= required

    def needs_approval(self, tool: str) -> bool:
        return not self.can_execute(tool)


class DNASeed(BaseModel):
    """The personality seed — starts fixed, evolves through interaction."""

    personality: str = ""
    values: list[str] = Field(default_factory=list)
    style: str = ""
    temperature: float = 0.7


class AgentEvolution(BaseModel):
    """Tracks how an agent grows over time."""

    total_interactions: int = 0
    total_tokens: int = 0
    total_cost: float = 0.0
    adaptations: list[dict] = Field(default_factory=list)
    learned_preferences: dict[str, str] = Field(default_factory=dict)
    efficiency_history: list[float] = Field(default_factory=list)


class AgentPermissions(BaseModel):
    budget_limit: float = 5.0
    auto_approve: bool = False
    classified_access: bool = False


class AgentConfig(BaseModel):
    """Full agent definition — loadable from YAML, Python, or UI."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str
    role: str = ""
    avatar: str = "⭐"
    color: str = "#5cc4c4"

    # LLM
    model: str = settings.effective_kimi_default_model
    provider: str = "kimi"

    # Identity
    dna: DNASeed = Field(default_factory=DNASeed)
    instructions: str = ""

    # Capabilities
    tools: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    trust: TrustLevel = Field(default_factory=TrustLevel)
    permissions: AgentPermissions = Field(default_factory=AgentPermissions)

    # Guild membership (fluid — can be multiple)
    guilds: list[str] = Field(default_factory=list)

    # Runtime state (not persisted to YAML)
    status: AgentStatus = AgentStatus.IDLE
    current_task: str | None = None
    health: int = 100
    evolution: AgentEvolution = Field(default_factory=AgentEvolution)


class AgentState(BaseModel):
    """Live runtime state stored in Redis."""

    agent_id: str
    status: AgentStatus = AgentStatus.IDLE
    current_task: str | None = None
    health: int = 100
    session_cost: float = 0.0
    session_tokens: int = 0
    last_active: datetime = Field(default_factory=datetime.utcnow)
    efficiency: float = 1.0
    uptime_start: datetime = Field(default_factory=datetime.utcnow)

    @property
    def uptime_seconds(self) -> float:
        return (datetime.utcnow() - self.uptime_start).total_seconds()

    def is_efficient(self, threshold: float = 0.3) -> bool:
        return self.efficiency >= threshold
