"""Repositories — async CRUD for all models to PostgreSQL.

Every in-memory store gets a Postgres twin. Write-through:
data goes to Redis (hot) AND Postgres (cold) simultaneously.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select, update, delete, func, desc, DateTime, JSON
from sqlalchemy.ext.asyncio import AsyncSession

from openguild.db import (
    async_session, AgentRow, GuildRow, MissionRow, MessageRow,
    TraceRow, WorldEntityRow, WorldRelationshipRow, WorldFactRow,
)

import structlog
log = structlog.get_logger()


class BaseRepository:
    """Base with session management."""

    async def _session(self) -> AsyncSession:
        return async_session()

    async def _execute(self, stmt):
        async with async_session() as session:
            result = await session.execute(stmt)
            await session.commit()
            return result

    async def _add(self, obj):
        async with async_session() as session:
            session.add(obj)
            await session.commit()
            await session.refresh(obj)
            return obj

    def _normalize_payload(self, row_cls, data: dict) -> dict:
        columns = {column.name: column for column in row_cls.__table__.columns}
        normalized = {}
        for key, value in data.items():
            column = columns.get(key)
            if column is None:
                continue
            normalized[key] = self._normalize_value(column.type, value)
        return normalized

    def _normalize_value(self, column_type, value):
        if value is None:
            return None
        if isinstance(column_type, DateTime) and isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return value
        if isinstance(column_type, JSON) and isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return value


class AgentRepository(BaseRepository):
    async def save(self, agent_data: dict) -> None:
        normalized = self._normalize_payload(AgentRow, agent_data)
        async with async_session() as session:
            existing = await session.get(AgentRow, normalized["id"])
            if existing:
                for k, v in normalized.items():
                    if hasattr(existing, k):
                        setattr(existing, k, v)
                existing.updated_at = datetime.utcnow()
            else:
                session.add(AgentRow(**normalized))
            await session.commit()

    async def get(self, agent_id: str) -> dict | None:
        async with async_session() as session:
            row = await session.get(AgentRow, agent_id)
            return self._row_to_dict(row) if row else None

    async def list_all(self) -> list[dict]:
        async with async_session() as session:
            result = await session.execute(select(AgentRow).order_by(AgentRow.name))
            return [self._row_to_dict(r) for r in result.scalars().all()]

    async def delete(self, agent_id: str) -> bool:
        async with async_session() as session:
            result = await session.execute(delete(AgentRow).where(AgentRow.id == agent_id))
            await session.commit()
            return result.rowcount > 0

    def _row_to_dict(self, row: AgentRow) -> dict:
        return {c.name: getattr(row, c.name) for c in AgentRow.__table__.columns}


class GuildRepository(BaseRepository):
    async def save(self, guild_data: dict) -> None:
        normalized = self._normalize_payload(GuildRow, guild_data)
        async with async_session() as session:
            existing = await session.get(GuildRow, normalized["id"])
            if existing:
                for k, v in normalized.items():
                    if hasattr(existing, k):
                        setattr(existing, k, v)
                existing.updated_at = datetime.utcnow()
            else:
                session.add(GuildRow(**normalized))
            await session.commit()

    async def list_all(self) -> list[dict]:
        async with async_session() as session:
            result = await session.execute(select(GuildRow).order_by(GuildRow.name))
            return [{c.name: getattr(r, c.name) for c in GuildRow.__table__.columns} for r in result.scalars().all()]

    async def delete(self, guild_id: str) -> bool:
        async with async_session() as session:
            result = await session.execute(delete(GuildRow).where(GuildRow.id == guild_id))
            await session.commit()
            return result.rowcount > 0


class MissionRepository(BaseRepository):
    async def save(self, data: dict) -> None:
        normalized = self._normalize_payload(MissionRow, data)
        async with async_session() as session:
            existing = await session.get(MissionRow, normalized["id"])
            if existing:
                for k, v in normalized.items():
                    if hasattr(existing, k): setattr(existing, k, v)
                existing.updated_at = datetime.utcnow()
            else:
                session.add(MissionRow(**normalized))
            await session.commit()

    async def list_all(self) -> list[dict]:
        async with async_session() as session:
            result = await session.execute(select(MissionRow).order_by(desc(MissionRow.created_at)))
            return [{c.name: getattr(r, c.name) for c in MissionRow.__table__.columns} for r in result.scalars().all()]

    async def delete(self, mission_id: str) -> bool:
        async with async_session() as session:
            result = await session.execute(delete(MissionRow).where(MissionRow.id == mission_id))
            await session.commit()
            return result.rowcount > 0


class MessageRepository(BaseRepository):
    async def save(self, msg_data: dict) -> None:
        normalized = self._normalize_payload(MessageRow, msg_data)
        async with async_session() as session:
            session.add(MessageRow(**normalized))
            await session.commit()

    async def get_history(self, channel: str, limit: int = 50) -> list[dict]:
        async with async_session() as session:
            result = await session.execute(
                select(MessageRow)
                .where(MessageRow.channel == channel)
                .order_by(desc(MessageRow.timestamp))
                .limit(limit)
            )
            rows = result.scalars().all()
            return [{c.name: getattr(r, c.name) for c in MessageRow.__table__.columns} for r in reversed(rows)]

    async def count(self, channel: str | None = None) -> int:
        async with async_session() as session:
            stmt = select(func.count(MessageRow.id))
            if channel:
                stmt = stmt.where(MessageRow.channel == channel)
            result = await session.execute(stmt)
            return result.scalar() or 0


class TraceRepository(BaseRepository):
    async def save(self, trace_data: dict) -> None:
        async with async_session() as session:
            filtered = self._normalize_payload(TraceRow, trace_data)
            session.add(TraceRow(**filtered))
            await session.commit()

    async def get_recent(self, limit: int = 50) -> list[dict]:
        async with async_session() as session:
            result = await session.execute(
                select(TraceRow).order_by(desc(TraceRow.timestamp)).limit(limit)
            )
            return [{c.name: getattr(r, c.name) for c in TraceRow.__table__.columns} for r in result.scalars().all()]

    async def get_by_agent(self, agent_id: str, limit: int = 50) -> list[dict]:
        async with async_session() as session:
            result = await session.execute(
                select(TraceRow)
                .where(TraceRow.agent_id == agent_id)
                .order_by(desc(TraceRow.timestamp))
                .limit(limit)
            )
            return [{c.name: getattr(r, c.name) for c in TraceRow.__table__.columns} for r in result.scalars().all()]

    async def get_stats(self) -> dict:
        async with async_session() as session:
            total = await session.execute(select(func.count(TraceRow.id)))
            total_cost = await session.execute(select(func.sum(TraceRow.cost_usd)))
            total_tokens = await session.execute(
                select(func.sum(TraceRow.input_tokens + TraceRow.output_tokens))
            )
            return {
                "total_traces": total.scalar() or 0,
                "total_cost": float(total_cost.scalar() or 0),
                "total_tokens": int(total_tokens.scalar() or 0),
            }


class WorldRepository(BaseRepository):
    async def save_entity(self, data: dict) -> None:
        normalized = self._normalize_payload(WorldEntityRow, data)
        async with async_session() as session:
            existing = await session.get(WorldEntityRow, normalized.get("id"))
            if existing:
                for k, v in normalized.items():
                    if hasattr(existing, k): setattr(existing, k, v)
                existing.updated_at = datetime.utcnow()
            else:
                session.add(WorldEntityRow(**normalized))
            await session.commit()

    async def save_relationship(self, data: dict) -> None:
        normalized = self._normalize_payload(WorldRelationshipRow, data)
        async with async_session() as session:
            session.add(WorldRelationshipRow(**normalized))
            await session.commit()

    async def save_fact(self, data: dict) -> None:
        normalized = self._normalize_payload(WorldFactRow, data)
        async with async_session() as session:
            session.add(WorldFactRow(**normalized))
            await session.commit()

    async def get_entities(self, entity_type: str | None = None, min_confidence: float = 0.0, limit: int = 100) -> list[dict]:
        async with async_session() as session:
            stmt = select(WorldEntityRow).where(WorldEntityRow.confidence >= min_confidence)
            if entity_type:
                stmt = stmt.where(WorldEntityRow.entity_type == entity_type)
            stmt = stmt.order_by(desc(WorldEntityRow.confidence)).limit(limit)
            result = await session.execute(stmt)
            return [{c.name: getattr(r, c.name) for c in WorldEntityRow.__table__.columns} for r in result.scalars().all()]

    async def get_facts(self, topic: str | None = None, limit: int = 50) -> list[dict]:
        async with async_session() as session:
            stmt = select(WorldFactRow).order_by(desc(WorldFactRow.confidence)).limit(limit)
            if topic:
                stmt = stmt.where(WorldFactRow.statement.ilike(f"%{topic}%"))
            result = await session.execute(stmt)
            return [{c.name: getattr(r, c.name) for c in WorldFactRow.__table__.columns} for r in result.scalars().all()]

    async def stats(self) -> dict:
        async with async_session() as session:
            entities = await session.execute(select(func.count(WorldEntityRow.id)))
            rels = await session.execute(select(func.count(WorldRelationshipRow.id)))
            facts = await session.execute(select(func.count(WorldFactRow.id)))
            return {
                "entities": entities.scalar() or 0,
                "relationships": rels.scalar() or 0,
                "facts": facts.scalar() or 0,
            }
