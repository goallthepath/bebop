import httpx
import pytest

from openguild.models.agent import AgentConfig, TrustLevel
from openguild.providers.base import KimiProvider, LLMResponse, ToolCall
from openguild.runtime.agent import Agent


class DummyBus:
    def __init__(self):
        self.published = []

    async def publish(self, channel, msg):
        self.published.append((channel, msg))

    async def subscribe(self, channel, callback):
        return None

    async def unsubscribe_all(self, agent_id):
        return None


class DummyMemory:
    def __init__(self):
        self.writes = []

    async def get_recent(self, limit=20):
        return []

    async def get_agent(self, agent_id, limit=10):
        return []

    async def set(self, key, value, agent_id=None):
        self.writes.append((key, value, agent_id))


class DummyTools:
    def has(self, name):
        return name == "web_search"

    def get_definition(self, name):
        return {
            "name": "web_search",
            "description": "Search the web",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                },
                "required": ["query"],
            },
        }

    async def execute(self, name, params):
        return f"found {params['query']}"


class DummyTraces:
    def __init__(self):
        self.records = []

    async def record(self, trace):
        self.records.append(trace)


class ScriptedProvider:
    def __init__(self):
        self.calls = []

    async def complete(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) == 1:
            return LLMResponse(
                text="Searching the web first.",
                reasoning="Need fresh data.",
                tool_calls=[ToolCall(id="call-1", tool="web_search", params={"query": "OpenGuild"})],
                input_tokens=11,
                output_tokens=5,
                assistant_message={
                    "role": "assistant",
                    "content": "Searching the web first.",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "web_search",
                                "arguments": '{"query":"OpenGuild"}',
                            },
                        }
                    ],
                },
                finish_reason="tool_calls",
            )

        assert kwargs["messages"][-1] == {
            "role": "tool",
            "tool_call_id": "call-1",
            "name": "web_search",
            "content": "found OpenGuild",
        }
        return LLMResponse(
            text="Done.",
            input_tokens=7,
            output_tokens=3,
            finish_reason="stop",
        )


class NoToolProvider:
    def __init__(self):
        self.calls = []

    async def complete(self, **kwargs):
        self.calls.append(kwargs)
        assert kwargs["tools"] == []
        return LLMResponse(
            text="Discussion only.",
            input_tokens=4,
            output_tokens=2,
            finish_reason="stop",
        )


@pytest.mark.asyncio
async def test_kimi_provider_uses_anthropic_messages_for_kimi_code():
    provider = KimiProvider(api_key="test-key")
    captured = {}

    async def fake_post(path, json, headers=None):
        captured["path"] = path
        captured["json"] = json
        captured["headers"] = headers
        return httpx.Response(
            200,
            request=httpx.Request("POST", f"{provider.base_url}{path}"),
            json={
                "id": "msg_123",
                "role": "assistant",
                "content": [
                    {
                        "type": "thinking",
                        "thinking": "Need current information.",
                    },
                    {
                        "type": "text",
                        "text": "Let me search.",
                    },
                    {
                        "type": "tool_use",
                        "id": "call-1",
                        "name": "web_search",
                        "input": {"query": "Moonshot AI"},
                    },
                ],
                "stop_reason": "tool_use",
                "usage": {"input_tokens": 10, "output_tokens": 4},
            },
        )

    provider.client.post = fake_post
    try:
        response = await provider.complete(
            model="kimi-code",
            system="system",
            messages=[{"role": "user", "content": "search"}],
            tools=[{
                "name": "web_search",
                "description": "Search the web",
                "parameters": {"type": "object"},
            }],
            temperature=0.1,
        )
    finally:
        await provider.close()

    assert captured["path"] == "/messages"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert "temperature" not in captured["json"]
    assert captured["json"]["max_tokens"] == 32768
    assert captured["json"]["model"] == "kimi-for-coding"
    assert captured["json"]["messages"][0]["content"][0]["text"] == "search"
    assert captured["json"]["tools"][0]["input_schema"] == {"type": "object"}
    assert response.reasoning == "Need current information."
    assert response.tool_calls[0].params == {"query": "Moonshot AI"}
    assert response.assistant_message["content"][2]["id"] == "call-1"
    assert response.model == "kimi-code"


@pytest.mark.asyncio
async def test_kimi_provider_surfaces_messages_api_errors():
    provider = KimiProvider(api_key="test-key")

    async def fake_post(path, json, headers=None):
        return httpx.Response(
            401,
            request=httpx.Request("POST", f"{provider.base_url}{path}"),
            json={"error": {"message": "Invalid Authentication"}},
        )

    provider.client.post = fake_post
    try:
        with pytest.raises(httpx.HTTPStatusError, match="401 Invalid Authentication"):
            await provider.complete(
                model="kimi-code",
                system="system",
                messages=[{"role": "user", "content": "search"}],
            )
    finally:
        await provider.close()


@pytest.mark.asyncio
async def test_agent_loops_tool_results_back_to_model():
    provider = ScriptedProvider()
    bus = DummyBus()
    memory = DummyMemory()
    tools = DummyTools()
    traces = DummyTraces()
    agent = Agent(
        config=AgentConfig(name="Spike", tools=["web_search"], trust=TrustLevel(level=10)),
        provider=provider,
        bus=bus,
        memory=memory,
        tools=tools,
        traces=traces,
    )

    result = await agent.run_task("Find current OpenGuild information.")

    assert len(provider.calls) == 2
    assert result.tokens == 26
    assert result.blocks[0].type == "thinking"
    assert result.blocks[-1].content == "Done."
    assert any(block.type == "tool_call" and block.result == "found OpenGuild" for block in result.blocks)
    assert memory.writes[0][1] == "found OpenGuild"
    assert traces.records[0].input_tokens == 18
    assert traces.records[0].output_tokens == 8


@pytest.mark.asyncio
async def test_agent_can_disable_tools_for_autonomy_discussion():
    provider = NoToolProvider()
    bus = DummyBus()
    memory = DummyMemory()
    tools = DummyTools()
    traces = DummyTraces()
    agent = Agent(
        config=AgentConfig(name="Jet", tools=["web_search"], trust=TrustLevel(level=10)),
        provider=provider,
        bus=bus,
        memory=memory,
        tools=tools,
        traces=traces,
    )

    result = await agent.run_task("Review the latest discussion and propose a decision.", allow_tools=False)

    assert len(provider.calls) == 1
    assert result.blocks[-1].content == "Discussion only."
    assert traces.records[0].input_tokens == 4
    assert traces.records[0].output_tokens == 2
