"""Tests for communication — negotiation, channels, guilds."""

import asyncio

import pytest

from openguild.communication.channels import Channel, ChannelManager
from openguild.communication.negotiation import NegotiationEngine, NegotiationType
from openguild.guilds.guild import GuildManager
from openguild.models import ChannelType, Message, ContentBlock, GuildConfig, GuildPolicy


# ── Channels ──

class TestChannel:
    def test_create(self):
        ch = Channel("test", ChannelType.WORLD, "Test Channel")
        assert ch.id == "test"
        assert ch.message_count == 0
        assert ch.token_count == 0

    def test_add_message(self):
        ch = Channel("test", ChannelType.WORLD)
        msg = Message(channel=ChannelType.WORLD, sender_id="a1", sender_name="Agent1",
                      blocks=[ContentBlock(type="text", content="Hello")], tokens=50)
        ch.add_message(msg)
        assert ch.message_count == 1
        assert ch.token_count == 50

    def test_pin_unpin(self):
        ch = Channel("test", ChannelType.WORLD)
        msg = Message(channel=ChannelType.WORLD, sender_id="a1", sender_name="A1",
                      blocks=[ContentBlock(type="text", content="Important")])
        ch.add_message(msg)
        ch.pin(msg)
        assert ch.pinned is not None
        assert msg.pinned is True
        ch.unpin()
        assert ch.pinned is None

    def test_members(self):
        ch = Channel("test", ChannelType.WORLD)
        ch.join("agent1")
        ch.join("agent2")
        assert "agent1" in ch.members
        assert len(ch.members) == 2
        ch.leave("agent1")
        assert len(ch.members) == 1

    def test_get_recent(self):
        ch = Channel("test", ChannelType.WORLD)
        for i in range(10):
            ch.add_message(Message(channel=ChannelType.WORLD, sender_id="a", sender_name="A",
                                   blocks=[ContentBlock(type="text", content=f"msg {i}")]))
        recent = ch.get_recent(5)
        assert len(recent) == 5

    def test_to_dict(self):
        ch = Channel("world", ChannelType.WORLD, "World", "#4a9ec8")
        d = ch.to_dict()
        assert d["id"] == "world"
        assert d["type"] == "world"
        assert d["color"] == "#4a9ec8"


class TestChannelManager:
    def test_defaults_created(self):
        cm = ChannelManager()
        channels = cm.list_channels()
        assert len(channels) == 4
        ids = [c["id"] for c in channels]
        assert "world" in ids
        assert "mission" in ids
        assert "guild" in ids
        assert "main" in ids

    def test_create_p2p(self):
        cm = ChannelManager()
        ch = cm.create_p2p_channel("spike", "jet")
        assert ch.channel_type == ChannelType.P2P
        # Same channel regardless of order
        ch2 = cm.create_p2p_channel("jet", "spike")
        assert ch.id == ch2.id

    def test_create_guild_channel(self):
        cm = ChannelManager()
        ch = cm.create_guild_channel("bebop", "Bebop", "#d44454")
        assert ch.channel_type == ChannelType.GUILD
        assert "guild:bebop" in [c["id"] for c in cm.list_channels()]

    def test_cannot_delete_defaults(self):
        cm = ChannelManager()
        assert cm.delete("world") is False
        assert cm.delete("mission") is False

    def test_can_delete_custom(self):
        cm = ChannelManager()
        cm.create_p2p_channel("a", "b")
        assert cm.delete("p2p:a:b") is True


# ── Negotiation ──

class TestNegotiationEngine:
    def test_strategy_selection_critical(self):
        engine = NegotiationEngine()
        strategy = engine.select_strategy("deploy to production", agent_count=5, is_critical=True)
        assert strategy == NegotiationType.CONSENSUS

    def test_strategy_selection_auction(self):
        engine = NegotiationEngine()
        strategy = engine.select_strategy("assign task to best agent", agent_count=5)
        assert strategy == NegotiationType.AUCTION

    def test_strategy_selection_routine(self):
        engine = NegotiationEngine()
        strategy = engine.select_strategy("check status of gate", agent_count=5)
        assert strategy == NegotiationType.ROUND_ROBIN

    def test_round_robin_basic(self):
        engine = NegotiationEngine()
        result = engine.negotiate_round_robin("scan gate", ["a1", "a2", "a3"])
        assert result.success is True
        assert result.winner in ["a1", "a2", "a3"]

    def test_round_robin_specialization(self):
        engine = NegotiationEngine()
        engine.register_agent("spike", ["network", "tracing"])
        engine.register_agent("ein", ["data", "correlation"])
        result = engine.negotiate_round_robin("trace network IPs", ["spike", "ein"], task_tags=["network"])
        assert result.winner == "spike"

    def test_round_robin_rotates(self):
        engine = NegotiationEngine()
        winners = set()
        for _ in range(6):
            result = engine.negotiate_round_robin("task", ["a1", "a2", "a3"])
            winners.add(result.winner)
        assert len(winners) == 3  # all agents should get a turn

    @pytest.mark.asyncio
    async def test_consensus(self):
        engine = NegotiationEngine()

        async def always_yes(agent_id, proposal):
            return True

        result = await engine.negotiate_consensus("deploy update", ["a1", "a2", "a3"], always_yes)
        assert result.success is True
        assert result.winner == "approved"
        assert len(result.votes) == 3

    @pytest.mark.asyncio
    async def test_consensus_rejected(self):
        engine = NegotiationEngine()

        async def always_no(agent_id, proposal):
            return False

        result = await engine.negotiate_consensus("bad idea", ["a1", "a2", "a3"], always_no)
        assert result.success is False
        assert result.winner == "rejected"

    @pytest.mark.asyncio
    async def test_auction(self):
        engine = NegotiationEngine()

        async def make_bid(agent_id, task):
            bids = {
                "fast": {"cost_estimate": 0.5, "quality_estimate": 0.7, "speed_estimate": 0.9},
                "cheap": {"cost_estimate": 0.1, "quality_estimate": 0.8, "speed_estimate": 0.5},
                "quality": {"cost_estimate": 0.8, "quality_estimate": 0.95, "speed_estimate": 0.3},
            }
            return bids.get(agent_id, {"cost_estimate": 1.0, "quality_estimate": 0.5, "speed_estimate": 0.5})

        result = await engine.negotiate_auction("analyze data", ["fast", "cheap", "quality"], make_bid)
        assert result.success is True
        assert result.winner is not None
        assert len(result.bids) == 3

    def test_history_tracked(self):
        engine = NegotiationEngine()
        engine.negotiate_round_robin("task1", ["a1", "a2"])
        engine.negotiate_round_robin("task2", ["a1", "a2"])
        history = engine.get_history()
        assert len(history) == 2


# ── Guilds ──

class TestGuildManager:
    def test_create_guild(self):
        gm = GuildManager()
        config = GuildConfig(name="Bebop", description="Investigation unit")
        g = gm.create(config)
        assert g.name == "Bebop"
        assert gm.get(g.id) is not None

    def test_join_leave(self):
        gm = GuildManager()
        g = gm.create(GuildConfig(name="Test"))
        gm.join(g.id, "agent1")
        gm.join(g.id, "agent2")
        assert len(gm.get_members(g.id)) == 2
        gm.leave(g.id, "agent1")
        assert len(gm.get_members(g.id)) == 1

    def test_multi_guild(self):
        gm = GuildManager()
        g1 = gm.create(GuildConfig(name="Guild1"))
        g2 = gm.create(GuildConfig(name="Guild2"))
        gm.join(g1.id, "agent1")
        gm.join(g2.id, "agent1")
        agent_guilds = gm.get_agent_guilds("agent1")
        assert len(agent_guilds) == 2

    def test_budget_check(self):
        gm = GuildManager()
        g = gm.create(GuildConfig(name="Test", policy=GuildPolicy(max_budget=10.0)))
        ok, msg = gm.check_budget(g.id, 5.0)
        assert ok is True
        ok, msg = gm.check_budget(g.id, 11.0)
        assert ok is False

    def test_budget_warning(self):
        gm = GuildManager()
        g = gm.create(GuildConfig(name="Test", policy=GuildPolicy(max_budget=10.0)))
        ok, msg = gm.check_budget(g.id, 8.5)
        assert ok is True
        assert "approaching" in msg

    def test_approval_required(self):
        gm = GuildManager()
        g = gm.create(GuildConfig(name="ISSP", policy=GuildPolicy(approval_required=True)))
        assert gm.requires_approval(g.id) is True

    def test_delete_guild(self):
        gm = GuildManager()
        g = gm.create(GuildConfig(name="Temp"))
        assert gm.delete(g.id) is True
        assert gm.get(g.id) is None

    def test_emergent_detection(self):
        gm = GuildManager()
        # Simulate frequent collaboration
        for _ in range(6):
            gm.record_collaboration("a1", "a2")
            gm.record_collaboration("a1", "a3")
            gm.record_collaboration("a2", "a3")
        clusters = gm.detect_emergent_guilds(min_collaborations=5)
        assert len(clusters) >= 1
        assert {"a1", "a2", "a3"}.issubset(clusters[0])

    def test_auto_form_guild(self):
        gm = GuildManager()
        g = gm.auto_form_guild({"a1", "a2"}, "Auto Team")
        assert g is not None
        assert g.created_by == "emergent"
        assert len(g.members) == 2
        # Should not duplicate
        g2 = gm.auto_form_guild({"a1", "a2"})
        assert g2 is None

    def test_update_guild(self):
        gm = GuildManager()
        g = gm.create(GuildConfig(name="Old"))
        updated = gm.update(g.id, name="New", description="Updated")
        assert updated.name == "New"
        assert updated.description == "Updated"
