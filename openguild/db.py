"""Database layer — SQLAlchemy async with PostgreSQL."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Column, String, Float, Integer, Boolean, DateTime, JSON, Text, ForeignKey, Index, func,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship

from openguild.config import settings


class Base(DeclarativeBase):
    pass


# ── Tables ──

class AgentRow(Base):
    __tablename__ = "agents"

    id = Column(String(32), primary_key=True)
    name = Column(String(128), nullable=False)
    role = Column(String(128), default="")
    avatar = Column(String(16), default="⭐")
    color = Column(String(16), default="#5cc4c4")
    model = Column(String(64), default=settings.effective_kimi_default_model)
    provider = Column(String(32), default="kimi")
    dna = Column(JSON, default=dict)
    instructions = Column(Text, default="")
    tools = Column(JSON, default=list)
    trust_level = Column(Integer, default=5)
    permissions = Column(JSON, default=dict)
    guilds = Column(JSON, default=list)
    evolution = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GuildRow(Base):
    __tablename__ = "guilds"

    id = Column(String(32), primary_key=True)
    name = Column(String(128), nullable=False)
    avatar = Column(String(16), default="⭐")
    color = Column(String(16), default="#5cc4c4")
    description = Column(Text, default="")
    policy = Column(JSON, default=dict)
    members = Column(JSON, default=list)
    created_by = Column(String(32), default="admin")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MissionRow(Base):
    __tablename__ = "missions"

    id = Column(String(32), primary_key=True)
    name = Column(String(256), nullable=False)
    priority = Column(String(16), default="MED")
    bounty = Column(String(32), default="")
    status = Column(String(16), default="planned")
    objectives = Column(JSON, default=list)
    assigned_agents = Column(JSON, default=list)
    assigned_guilds = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MessageRow(Base):
    __tablename__ = "messages"

    id = Column(String(32), primary_key=True)
    channel = Column(String(32), nullable=False, index=True)
    sender_id = Column(String(32), nullable=False)
    sender_name = Column(String(128), nullable=False)
    blocks = Column(JSON, default=list)
    guild_id = Column(String(32), nullable=True)
    reply_to = Column(String(32), nullable=True)
    reference = Column(String(256), nullable=True)
    reactions = Column(JSON, default=list)
    pinned = Column(Boolean, default=False)
    tokens = Column(Integer, nullable=True)
    model = Column(String(64), nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)


class TraceRow(Base):
    __tablename__ = "traces"
    __table_args__ = (
        Index("ix_traces_agent_ts", "agent_id", "timestamp"),
    )

    id = Column(String(64), primary_key=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    agent_id = Column(String(32), nullable=False, index=True)
    guild_id = Column(String(32), nullable=True)
    channel = Column(String(32), nullable=True)
    provider = Column(String(32), default="")
    model = Column(String(64), default="")
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    duration_ms = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)
    tools_called = Column(JSON, default=list)
    memory_reads = Column(JSON, default=list)
    memory_writes = Column(JSON, default=list)
    task = Column(Text, default="")
    reasoning = Column(Text, nullable=True)
    action = Column(String(64), default="")
    result = Column(Text, default="")
    quality_score = Column(Float, nullable=True)
    efficiency = Column(Float, nullable=True)
    negotiation_type = Column(String(32), nullable=True)
    negotiation_peers = Column(JSON, default=list)
    negotiation_outcome = Column(String(256), nullable=True)


class WorldEntityRow(Base):
    __tablename__ = "world_entities"

    id = Column(String(32), primary_key=True)
    entity_type = Column(String(32), nullable=False, index=True)
    name = Column(String(256), nullable=False, index=True)
    properties = Column(JSON, default=dict)
    confidence = Column(Float, default=0.5)
    sources = Column(JSON, default=list)
    discovered_by = Column(String(32), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WorldRelationshipRow(Base):
    __tablename__ = "world_relationships"

    id = Column(String(32), primary_key=True)
    entity_a = Column(String(32), ForeignKey("world_entities.id"), index=True)
    entity_b = Column(String(32), ForeignKey("world_entities.id"), index=True)
    relation_type = Column(String(64), nullable=False)
    confidence = Column(Float, default=0.5)
    evidence = Column(JSON, default=list)
    discovered_by = Column(String(32), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class WorldFactRow(Base):
    __tablename__ = "world_facts"

    id = Column(String(32), primary_key=True)
    statement = Column(Text, nullable=False)
    confidence = Column(Float, default=0.5)
    sources = Column(JSON, default=list)
    contradictions = Column(JSON, default=list)
    agent_id = Column(String(32), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


# ── Engine + Session ──

engine = create_async_engine(settings.database_url, echo=False, pool_size=10, max_overflow=20)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db() -> None:
    """Create all tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncSession:
    async with async_session() as session:
        return session
