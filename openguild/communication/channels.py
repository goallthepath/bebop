"""Channel management — lifecycle, history, metadata."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime

import structlog

from openguild.models import Message, ChannelType

log = structlog.get_logger()


class Channel:
    """A single communication channel with history and metadata."""

    __slots__ = ("id", "channel_type", "label", "color", "pinned", "history", "members", "created_at", "metadata")

    def __init__(self, channel_id: str, channel_type: ChannelType, label: str = "", color: str = "#4a9ec8"):
        self.id = channel_id
        self.channel_type = channel_type
        self.label = label or channel_id
        self.color = color
        self.pinned: Message | None = None
        self.history: deque[Message] = deque(maxlen=500)
        self.members: set[str] = set()
        self.created_at = datetime.utcnow()
        self.metadata: dict = {}

    @property
    def message_count(self) -> int:
        return len(self.history)

    @property
    def token_count(self) -> int:
        return sum(m.tokens or 0 for m in self.history)

    def add_message(self, msg: Message) -> None:
        if msg.sender_id:
            self.members.add(msg.sender_id)
        self.history.append(msg)

    def get_recent(self, limit: int = 50) -> list[dict]:
        items = list(self.history)[-limit:]
        return [m.model_dump(mode="json") for m in items]

    def pin(self, msg: Message) -> None:
        self.pinned = msg
        msg.pinned = True

    def unpin(self) -> None:
        if self.pinned:
            self.pinned.pinned = False
        self.pinned = None

    def join(self, agent_id: str) -> None:
        self.members.add(agent_id)

    def leave(self, agent_id: str) -> None:
        self.members.discard(agent_id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.channel_type.value,
            "label": self.label,
            "color": self.color,
            "members": list(self.members),
            "message_count": self.message_count,
            "token_count": self.token_count,
            "has_pinned": self.pinned is not None,
        }


class ChannelManager:
    """Manages all channels in the system."""

    def __init__(self):
        self._channels: dict[str, Channel] = {}
        self._init_defaults()

    def _init_defaults(self) -> None:
        """Create the 4 default channels."""
        defaults = [
            ("world", ChannelType.WORLD, "World", "#4a9ec8"),
            ("mission", ChannelType.MISSION, "Mission", "#dfa030"),
            ("guild", ChannelType.GUILD, "Guild", "#e8713a"),
            ("main", ChannelType.MAIN, "Main", "#d44454"),
        ]
        for cid, ctype, label, color in defaults:
            self._channels[cid] = Channel(cid, ctype, label, color)

    def get(self, channel_id: str) -> Channel | None:
        return self._channels.get(channel_id)

    def get_or_create(self, channel_id: str, channel_type: ChannelType = ChannelType.P2P, **kwargs) -> Channel:
        if channel_id not in self._channels:
            self._channels[channel_id] = Channel(channel_id, channel_type, **kwargs)
            log.info("channel_created", channel=channel_id, type=channel_type.value)
        return self._channels[channel_id]

    def create_guild_channel(self, guild_id: str, label: str, color: str) -> Channel:
        cid = f"guild:{guild_id}"
        return self.get_or_create(cid, ChannelType.GUILD, label=label, color=color)

    def create_mission_channel(self, mission_id: str, label: str) -> Channel:
        cid = f"mission:{mission_id}"
        return self.get_or_create(cid, ChannelType.MISSION, label=label, color="#dfa030")

    def create_p2p_channel(self, agent_a: str, agent_b: str) -> Channel:
        cid = f"p2p:{min(agent_a, agent_b)}:{max(agent_a, agent_b)}"
        return self.get_or_create(cid, ChannelType.P2P, label=f"{agent_a} ↔ {agent_b}")

    def add_message(self, channel_id: str, msg: Message) -> None:
        ch = self.get(channel_id)
        if ch:
            ch.add_message(msg)

    def list_channels(self) -> list[dict]:
        return [ch.to_dict() for ch in self._channels.values()]

    def delete(self, channel_id: str) -> bool:
        if channel_id in self._channels and channel_id not in ("world", "mission", "guild", "main"):
            del self._channels[channel_id]
            return True
        return False
