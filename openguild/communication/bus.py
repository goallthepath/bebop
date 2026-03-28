"""Communication bus — Redis PubSub for agent-to-agent and agent-to-UI messaging."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Awaitable

import redis.asyncio as aioredis
import structlog

from openguild.models import Message

log = structlog.get_logger()

Callback = Callable[[dict], Awaitable[None]]


class MessageBus:
    """Redis-backed message bus for all OpenGuild communication.

    Channels:
        world         — broadcast to all agents
        mission:{id}  — mission-specific
        guild:{id}    — guild-specific
        agent:{id}    — direct to agent (P2P)
        main          — commander ↔ agent private
        approvals     — approval queue
        system        — system events
    """

    def __init__(self, redis_url: str):
        self._redis_url = redis_url
        self._redis: aioredis.Redis | None = None
        self._pubsub: aioredis.client.PubSub | None = None
        self._subscriptions: dict[str, list[Callback]] = {}
        self._ws_callbacks: list[Callback] = []  # WebSocket bridge
        self._listener_task: asyncio.Task | None = None

    async def connect(self) -> None:
        self._redis = aioredis.from_url(self._redis_url)
        self._pubsub = self._redis.pubsub()
        self._listener_task = asyncio.create_task(self._listen())
        log.info("bus_connected", url=self._redis_url)

    async def disconnect(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
        if self._pubsub:
            await self._pubsub.unsubscribe()
            await self._pubsub.close()
        if self._redis:
            await self._redis.close()
        log.info("bus_disconnected")

    async def publish(self, channel: str, message: Any) -> None:
        """Publish a message to a channel."""
        if isinstance(message, Message):
            data = message.model_dump(mode="json")
        elif hasattr(message, "model_dump"):
            data = message.model_dump(mode="json")
        else:
            data = message

        payload = json.dumps({"channel": channel, "data": data})
        if self._redis:
            await self._redis.publish(channel, payload)

        # Also forward to WebSocket bridge
        for cb in self._ws_callbacks:
            try:
                await cb({"channel": channel, "data": data})
            except Exception as e:
                log.error("ws_callback_error", error=str(e))

    async def subscribe(self, channel: str, callback: Callback) -> None:
        """Subscribe to a channel."""
        if channel not in self._subscriptions:
            self._subscriptions[channel] = []
            if self._pubsub:
                await self._pubsub.subscribe(channel)
        self._subscriptions[channel].append(callback)
        # Track callback ownership
        if not hasattr(self, '_callback_owners'):
            self._callback_owners: dict[int, str] = {}
        log.debug("subscribed", channel=channel)

    async def unsubscribe_all(self, agent_id: str) -> None:
        """Remove all subscriptions for an agent by removing its callbacks."""
        for channel in list(self._subscriptions.keys()):
            # Remove callbacks that were registered by this agent
            # We identify them by checking if they're bound methods of the agent
            original = self._subscriptions[channel]
            filtered = []
            for cb in original:
                # Check if callback is a bound method with a reference to agent_id
                owner = getattr(cb, '__self__', None)
                if owner and hasattr(owner, 'id') and owner.id == agent_id:
                    continue  # skip this callback
                filtered.append(cb)
            self._subscriptions[channel] = filtered
            if not filtered and self._pubsub and channel not in ("world", "main", "approvals", "system"):
                await self._pubsub.unsubscribe(channel)
        log.debug("unsubscribed_all", agent_id=agent_id)

    def on_ws_message(self, callback: Callback) -> None:
        """Register a callback for WebSocket bridge."""
        self._ws_callbacks.append(callback)

    async def _listen(self) -> None:
        """Background listener for Redis PubSub messages."""
        if not self._pubsub:
            return
        try:
            async for raw in self._pubsub.listen():
                if raw["type"] != "message":
                    continue
                try:
                    payload = json.loads(raw["data"])
                    channel = payload.get("channel", raw["channel"].decode() if isinstance(raw["channel"], bytes) else raw["channel"])
                    data = payload.get("data", payload)
                    callbacks = self._subscriptions.get(channel, [])
                    for cb in callbacks:
                        try:
                            await cb(data)
                        except Exception as e:
                            log.error("callback_error", channel=channel, error=str(e))
                except json.JSONDecodeError:
                    continue
        except asyncio.CancelledError:
            pass


class P2PNegotiator:
    """Handles peer-to-peer negotiation between agents.

    Three modes:
    - Consensus: propose → vote → majority wins
    - Auction: post task → agents bid → best bid wins
    - Round-Robin: distribute by specialization match
    """

    def __init__(self, bus: MessageBus):
        self.bus = bus

    async def propose_consensus(self, proposer_id: str, proposal: str, voters: list[str]) -> dict:
        """Start a consensus vote among agents."""
        vote_channel = f"vote:{proposer_id}:{id(proposal)}"
        votes: dict[str, bool] = {}
        event = asyncio.Event()

        async def on_vote(data: dict) -> None:
            votes[data["voter"]] = data["approve"]
            if len(votes) >= len(voters):
                event.set()

        await self.bus.subscribe(vote_channel, on_vote)
        await self.bus.publish("world", {
            "type": "consensus_proposal",
            "proposer": proposer_id,
            "proposal": proposal,
            "voters": voters,
            "vote_channel": vote_channel,
        })

        try:
            await asyncio.wait_for(event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            pass

        approvals = sum(1 for v in votes.values() if v)
        return {
            "approved": approvals > len(voters) / 2,
            "votes": votes,
            "total": len(voters),
            "approvals": approvals,
        }

    async def start_auction(self, task: str, agents: list[str], timeout: float = 15.0) -> dict:
        """Post a task for agents to bid on."""
        auction_channel = f"auction:{id(task)}"
        bids: dict[str, dict] = {}
        event = asyncio.Event()

        async def on_bid(data: dict) -> None:
            bids[data["agent"]] = data
            if len(bids) >= len(agents):
                event.set()

        await self.bus.subscribe(auction_channel, on_bid)
        await self.bus.publish("world", {
            "type": "auction",
            "task": task,
            "agents": agents,
            "bid_channel": auction_channel,
        })

        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

        if not bids:
            return {"winner": None, "bids": {}}

        # Best bid: lowest cost * highest quality estimate
        winner = min(bids.items(), key=lambda x: x[1].get("cost_estimate", float("inf")))
        return {"winner": winner[0], "bids": bids}
