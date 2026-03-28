"""Guild system — CRUD, policies, emergent formation, fluid membership."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime

import structlog

from openguild.models import GuildConfig, GuildPolicy

log = structlog.get_logger()


class GuildManager:
    """Manages all guilds in the OpenGuild system.

    Guilds can be:
    - Created by admin (static)
    - Formed emergently by agents (based on collaboration patterns)
    - Fluid: agents can be in multiple guilds simultaneously
    """

    def __init__(self):
        self._guilds: dict[str, GuildConfig] = {}
        self._collaboration_log: list[tuple[str, str, datetime]] = []  # (agent_a, agent_b, time)

    # ── CRUD ──

    def create(self, config: GuildConfig) -> GuildConfig:
        self._guilds[config.id] = config
        log.info("guild_created", guild=config.name, id=config.id, by=config.created_by)
        return config

    def get(self, guild_id: str) -> GuildConfig | None:
        return self._guilds.get(guild_id)

    def list_all(self) -> list[GuildConfig]:
        return list(self._guilds.values())

    def update(self, guild_id: str, **kwargs) -> GuildConfig | None:
        g = self._guilds.get(guild_id)
        if not g:
            return None
        for k, v in kwargs.items():
            if hasattr(g, k):
                setattr(g, k, v)
        log.info("guild_updated", guild=guild_id, fields=list(kwargs.keys()))
        return g

    def delete(self, guild_id: str) -> bool:
        if guild_id in self._guilds:
            del self._guilds[guild_id]
            log.info("guild_deleted", guild=guild_id)
            return True
        return False

    # ── Membership (fluid) ──

    def join(self, guild_id: str, agent_id: str) -> bool:
        g = self._guilds.get(guild_id)
        if not g:
            return False
        if agent_id not in g.members:
            g.members.append(agent_id)
            log.info("guild_join", guild=guild_id, agent=agent_id)
        return True

    def leave(self, guild_id: str, agent_id: str) -> bool:
        g = self._guilds.get(guild_id)
        if not g:
            return False
        if agent_id in g.members:
            g.members.remove(agent_id)
            log.info("guild_leave", guild=guild_id, agent=agent_id)
        return True

    def get_agent_guilds(self, agent_id: str) -> list[GuildConfig]:
        return [g for g in self._guilds.values() if agent_id in g.members]

    def get_members(self, guild_id: str) -> list[str]:
        g = self._guilds.get(guild_id)
        return list(g.members) if g else []

    # ── Policy Enforcement ──

    def check_budget(self, guild_id: str, current_cost: float) -> tuple[bool, str]:
        """Check if guild is within budget."""
        g = self._guilds.get(guild_id)
        if not g:
            return True, ""
        if current_cost > g.policy.max_budget:
            return False, f"Guild {g.name} budget exceeded: ${current_cost:.2f} > ${g.policy.max_budget:.2f}"
        if current_cost > g.policy.max_budget * 0.8:
            return True, f"Guild {g.name} approaching budget limit: ${current_cost:.2f} / ${g.policy.max_budget:.2f}"
        return True, ""

    def requires_approval(self, guild_id: str) -> bool:
        g = self._guilds.get(guild_id)
        return g.policy.approval_required if g else False

    # ── Emergent Formation ──

    def record_collaboration(self, agent_a: str, agent_b: str) -> None:
        """Record that two agents collaborated (for emergent guild formation)."""
        self._collaboration_log.append((agent_a, agent_b, datetime.utcnow()))
        # Keep last 1000 collaborations
        if len(self._collaboration_log) > 1000:
            self._collaboration_log = self._collaboration_log[-1000:]

    def detect_emergent_guilds(self, min_collaborations: int = 5, min_members: int = 2) -> list[set[str]]:
        """Detect groups of agents that collaborate frequently.

        Returns clusters of agent IDs that might form a guild.
        """
        # Count pairwise collaborations
        pair_counts: dict[tuple[str, str], int] = defaultdict(int)
        for a, b, _ in self._collaboration_log:
            pair = (min(a, b), max(a, b))
            pair_counts[pair] += 1

        # Find strongly connected pairs
        strong_pairs = {pair for pair, count in pair_counts.items() if count >= min_collaborations}
        if not strong_pairs:
            return []

        # Simple clustering: merge overlapping pairs
        clusters: list[set[str]] = []
        for a, b in strong_pairs:
            merged = False
            for cluster in clusters:
                if a in cluster or b in cluster:
                    cluster.add(a)
                    cluster.add(b)
                    merged = True
                    break
            if not merged:
                clusters.append({a, b})

        # Filter by minimum size
        return [c for c in clusters if len(c) >= min_members]

    def auto_form_guild(self, agent_ids: set[str], name_hint: str = "") -> GuildConfig | None:
        """Automatically create a guild from a detected cluster."""
        # Check if a guild with these exact members already exists
        for g in self._guilds.values():
            if set(g.members) == agent_ids:
                return None  # already exists

        guild_id = f"auto_{uuid.uuid4().hex[:6]}"
        name = name_hint or f"Emergent Guild ({len(agent_ids)} agents)"
        config = GuildConfig(
            id=guild_id,
            name=name,
            description=f"Auto-formed from {len(agent_ids)} frequently collaborating agents",
            members=list(agent_ids),
            created_by="emergent",
            policy=GuildPolicy(auto_formation=True),
        )
        self.create(config)
        log.info("guild_auto_formed", guild=name, members=list(agent_ids))
        return config

    # ── Serialization ──

    def to_dict_list(self) -> list[dict]:
        return [g.model_dump(mode="json") for g in self._guilds.values()]

    def load_from_yaml(self, data: dict) -> GuildConfig:
        """Load a guild from YAML data."""
        policy_data = data.pop("policy", {})
        config = GuildConfig(**data, policy=GuildPolicy(**policy_data) if policy_data else GuildPolicy())
        return self.create(config)
