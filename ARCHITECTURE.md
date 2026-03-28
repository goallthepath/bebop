# OpenGuild — Multi-Agent Framework Architecture

> "Agents don't work for you. They negotiate, evolve, and build a world."

## Design Decisions (compiled from 20 architectural choices)

### Core DNA
| # | Decision | Choice |
|---|----------|--------|
| 1 | Language | **Python 3.12+ / FastAPI / asyncio** |
| 2 | Orchestration | **Peer-to-Peer** (no central supervisor — agents negotiate directly) |
| 3 | LLM Provider | **Kimi (Moonshot AI)** as primary, provider-agnostic interface |
| 4 | Communication | **WebSocket** (persistent, bidirectional, real-time) |
| 5 | Persistence | **Redis** (hot: sessions, state, pubsub) + **PostgreSQL** (cold: history, traces, world model) |
| 6 | Memory Model | **Shared Memory Pool** (all agents read/write, no silos) |
| 7 | Tool System | **OpenClaw-style** own interface (exec, browser, web_search, memory, read/write_file) |
| 8 | Autonomy | **Configurable Trust-Level per Agent** (0=needs approval, 10=full autonomy) |
| 9 | Cost Control | **Budget-Limits + Efficiency Metric** (cost/output ratio → inefficient agents get suspended) |
| 10 | Guild Membership | **Fluid + Emergent + Admin Override** (agents in multiple guilds, guilds self-form, admin can force) |
| 11 | Agent Identity | **DNA-Seed + Emergent Evolution** (starts with personality seed, grows through interaction) |
| 12 | P2P Negotiation | **Multi-modal** (consensus for group decisions, auction for task claims, round-robin for routine) |
| 13 | Observability | **Full Trace** (every LLM call, every token, every decision point) |
| 14 | World System | **Epistemic World Model** (agents research real world → build shared mental model) |
| 15 | Users | **Single-User / Commander** model |
| 16 | Deployment | **Docker Compose** (phase 1) → **Web Service** (phase 2) |
| 17 | Sandbox | **Identical Copy, Isolated Environment** (same code, no shared state) |
| 18 | Agent Definition | **Hybrid** (YAML config + Python class + UI — all three are equal citizens) |
| 19 | Build Order | **All layers simultaneously** (thin vertical slice, then widen) |
| 20 | Priority | **Stability > Features > DX > Uniqueness** |

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    BEBOP UI (React)                          │
│         WebSocket ↕ REST API ↕ SSE Streams                  │
├─────────────────────────────────────────────────────────────┤
│                    GATEWAY (FastAPI)                         │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────────┐  │
│  │ Auth     │ │ Router   │ │ WS Hub   │ │ Trace Collector│  │
│  └──────────┘ └──────────┘ └──────────┘ └───────────────┘  │
├─────────────────────────────────────────────────────────────┤
│                    AGENT RUNTIME                            │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ Agent Loop: perceive → think → negotiate → act → log │   │
│  ├──────────┬──────────┬──────────┬─────────────────────┤   │
│  │ DNA Seed │ Memory   │ Tools    │ Efficiency Monitor  │   │
│  └──────────┴──────────┴──────────┴─────────────────────┘   │
├─────────────────────────────────────────────────────────────┤
│                 COMMUNICATION BUS                           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐   │
│  │ Channels │ │ P2P Mesh │ │ Negotia- │ │ Guild        │   │
│  │ (W/M/G/P)│ │ (direct) │ │ tion Eng.│ │ Formation    │   │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘   │
├─────────────────────────────────────────────────────────────┤
│                    DATA LAYER                               │
│  ┌──────────────────┐  ┌────────────────────────────────┐   │
│  │ Redis (hot)       │  │ PostgreSQL (cold)               │   │
│  │ • Sessions        │  │ • Agent definitions             │   │
│  │ • Shared Memory   │  │ • Full traces                   │   │
│  │ • PubSub channels │  │ • World Model (knowledge graph) │   │
│  │ • Agent state     │  │ • Guild history                 │   │
│  │ • Approval queue  │  │ • Efficiency metrics            │   │
│  └──────────────────┘  └────────────────────────────────┘   │
├─────────────────────────────────────────────────────────────┤
│                 WORLD MODEL ENGINE                          │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐   │
│  │ Research │ │ Knowledge│ │ Entity   │ │ Confidence   │   │
│  │ Pipeline │ │ Graph    │ │ Resolver │ │ Scoring      │   │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘   │
├─────────────────────────────────────────────────────────────┤
│                    SANDBOX                                  │
│  ┌──────────────────────────────────────────────────────┐   │
│  │ Identical copy — isolated Redis + isolated memory     │   │
│  │ Shadow agents: same DNA, no external side effects     │   │
│  └──────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

---

## Layer Details

### 1. Gateway (FastAPI)

The single entry point. Serves the Bebop UI, manages WebSocket connections,
and routes messages between the commander and agent runtime.

```
POST   /api/agents              → Create agent (YAML, JSON, or Python)
GET    /api/agents              → List agents with health/efficiency
PUT    /api/agents/{id}         → Update agent config
DELETE /api/agents/{id}         → Suspend/delete agent
POST   /api/agents/{id}/invoke  → Direct command to agent

POST   /api/guilds              → Create guild
GET    /api/guilds              → List guilds with members
PUT    /api/guilds/{id}         → Update guild policy
POST   /api/guilds/{id}/join    → Agent joins guild
POST   /api/guilds/{id}/leave   → Agent leaves guild

POST   /api/missions            → Create mission
GET    /api/missions            → List missions
PUT    /api/missions/{id}       → Update mission

POST   /api/chat/{channel}      → Send message to channel
GET    /api/chat/{channel}/history → Channel history

GET    /api/world               → Current world model
GET    /api/traces              → Query traces

POST   /api/sandbox/spawn       → Spawn sandbox environment
POST   /api/sandbox/exec        → Execute in sandbox
DELETE /api/sandbox             → Tear down sandbox

WS     /ws                      → Primary WebSocket (all real-time events)
```

### 2. Agent Runtime

The core loop every agent runs:

```
PERCEIVE  → Read shared memory, check channels, receive messages
THINK     → LLM call with DNA-seed context + memory + current task
NEGOTIATE → If task requires collaboration: consensus/auction/round-robin
ACT       → Execute tools, write to memory, post to channels
LOG       → Full trace: input tokens, output tokens, duration, cost, result
EVALUATE  → Update efficiency score (output_value / cost)
```

**Trust Levels (0-10):**
- 0-2: Every action needs commander approval
- 3-5: Tool calls need approval, messages are free
- 6-8: Most actions autonomous, only destructive ops need approval
- 9-10: Full autonomy, commander gets notified post-facto

**Efficiency Metric:**
```python
efficiency = (tasks_completed * quality_score) / total_cost
# If efficiency < threshold for N cycles → agent suspended
# Suspended agents can be reconfigured or terminated
```

### 3. Communication Bus

Four channel types (matching Bebop UI):
- **World** — All agents, broadcast
- **Mission** — Agents assigned to active mission
- **Guild** — Inter-guild communication (guild tags on messages)
- **Main** — Private commander ↔ agent

P2P negotiation protocols:
- **Consensus**: Agent proposes → others vote → majority wins → execute
- **Auction**: Task posted → agents bid (speed/cost/quality) → best bid wins
- **Round-Robin**: Routine tasks distributed by specialization match

All messages flow through Redis PubSub for real-time delivery,
persisted to PostgreSQL for history/traces.

### 4. DNA-Seed System

Each agent starts with a DNA-seed (YAML/Python/UI):

```yaml
# agents/spike.yaml
name: Spike
role: Lead Investigator
dna:
  personality: "Direct, analytical. Follows the data."
  values: ["accuracy", "thoroughness", "independence"]
  style: "terse, technical, evidence-based"
  temperature: 0.3
  
instructions: |
  Primary investigator. Full tool access.
  Accuracy over speed. Cross-reference everything.
  
trust_level: 8
tools: [web_search, exec, analyze, browser]
budget_limit: 5.00
guild: bebop

# Evolution tracking (auto-populated)
evolution:
  interactions: 0
  adaptations: []
  learned_preferences: {}
  efficiency_history: []
```

The DNA grows through interaction:
- `learned_preferences` accumulates what works
- `adaptations` tracks how the agent's behavior shifted
- `efficiency_history` feeds the natural selection system

### 5. World Model Engine

Not a game world — an **epistemic model of reality**.

```
RESEARCH PIPELINE:
  Agent triggers research → web_search/browser tools
  → Raw data extracted
  → Entity Resolver: identifies people, orgs, locations, events
  → Knowledge Graph: stores entities + relationships + confidence scores
  → Confidence Scoring: how sure are we? (multiple sources = higher confidence)
  → World Model updated
  → All agents can query the shared model

STORAGE (PostgreSQL):
  entities:       id, type, name, properties, confidence, sources, updated_at
  relationships:  entity_a, entity_b, rel_type, confidence, evidence
  facts:          id, statement, confidence, sources[], contradictions[]
  
QUERY INTERFACE:
  world.entities(type="person", confidence>0.8)
  world.relationships(entity="Gate 7", depth=2)
  world.facts(topic="Red Dragon", min_confidence=0.7)
  world.contradictions()  # facts that conflict — agents should resolve
```

### 6. Sandbox

Identical copy of the runtime with:
- Own Redis instance (no shared state)
- Own memory pool (clean slate or snapshot)
- Same tools but with mocked external calls
- Shadow agents: same DNA, prefixed with [SANDBOX]
- No cost tracking against main budget
- Full trace for debugging

```python
sandbox = await runtime.spawn_sandbox(
    agents=["spike", "ein"],        # which agents to shadow
    snapshot_memory=False,           # clean slate or copy current
    mock_external=True,             # mock web_search, browser etc.
    ttl=3600,                       # auto-destroy after 1 hour
)
result = await sandbox.exec("spike.run('test IP trace')")
await sandbox.destroy()
```

### 7. Full Trace System

Every LLM call produces a trace record:

```python
@dataclass
class TraceRecord:
    id: str
    timestamp: datetime
    agent_id: str
    guild_id: str | None
    channel: str
    
    # LLM details
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    duration_ms: int
    cost_usd: float
    
    # Context
    system_prompt_hash: str
    tools_available: list[str]
    tools_called: list[ToolCall]
    memory_reads: list[str]
    memory_writes: list[str]
    
    # Decision
    task: str
    reasoning: str | None
    action: str
    result: str
    
    # Evaluation
    quality_score: float | None     # 0-1, scored by evaluator
    efficiency: float | None        # output_value / cost
    
    # Negotiation (if P2P)
    negotiation_type: str | None    # consensus/auction/round-robin
    negotiation_peers: list[str]
    negotiation_outcome: str | None
```

---

## Project Structure

```
openguild/
├── docker-compose.yml          # Redis + Postgres + API
├── pyproject.toml               # Dependencies
├── README.md
│
├── openguild/
│   ├── __init__.py
│   ├── main.py                  # FastAPI app entry
│   ├── config.py                # Settings from env/yaml
│   │
│   ├── gateway/
│   │   ├── __init__.py
│   │   ├── app.py               # FastAPI routes
│   │   ├── websocket.py         # WS hub + channel routing
│   │   ├── auth.py              # Commander auth (token-based)
│   │   └── middleware.py        # CORS, logging, error handling
│   │
│   ├── runtime/
│   │   ├── __init__.py
│   │   ├── agent.py             # Agent class + core loop
│   │   ├── dna.py               # DNA-Seed loader + evolution
│   │   ├── trust.py             # Trust level enforcement
│   │   ├── efficiency.py        # Cost/output tracking + suspension
│   │   └── loop.py              # perceive→think→negotiate→act→log
│   │
│   ├── communication/
│   │   ├── __init__.py
│   │   ├── bus.py               # Redis PubSub wrapper
│   │   ├── channels.py          # World/Mission/Guild/Main
│   │   ├── p2p.py               # Direct agent-to-agent
│   │   └── negotiation.py       # Consensus/Auction/RoundRobin
│   │
│   ├── guilds/
│   │   ├── __init__.py
│   │   ├── guild.py             # Guild class + policies
│   │   ├── formation.py         # Emergent guild creation
│   │   └── membership.py        # Join/leave/fluid assignment
│   │
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── registry.py          # Tool registration + dispatch
│   │   ├── exec_tool.py         # Code execution
│   │   ├── web_search.py        # Web search
│   │   ├── browser.py           # Web browsing
│   │   ├── file_tools.py        # read_file, write_file
│   │   ├── memory_tool.py       # Shared memory read/write
│   │   └── analyze.py           # Data analysis
│   │
│   ├── memory/
│   │   ├── __init__.py
│   │   ├── pool.py              # Shared memory pool (Redis)
│   │   └── persistence.py       # Cold storage (Postgres)
│   │
│   ├── world/
│   │   ├── __init__.py
│   │   ├── model.py             # World model manager
│   │   ├── research.py          # Research pipeline
│   │   ├── knowledge_graph.py   # Entity + relationship store
│   │   ├── entity_resolver.py   # Deduplicate, merge entities
│   │   └── confidence.py        # Confidence scoring
│   │
│   ├── traces/
│   │   ├── __init__.py
│   │   ├── collector.py         # Trace ingestion
│   │   ├── storage.py           # Postgres trace storage
│   │   └── query.py             # Trace query API
│   │
│   ├── sandbox/
│   │   ├── __init__.py
│   │   ├── manager.py           # Spawn/destroy sandboxes
│   │   ├── shadow.py            # Shadow agent creation
│   │   └── isolation.py         # Redis/memory isolation
│   │
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── base.py              # Abstract LLM provider
│   │   ├── kimi.py              # Kimi/Moonshot integration
│   │   └── registry.py          # Provider selection
│   │
│   └── models/
│       ├── __init__.py
│       ├── agent.py             # Agent data models
│       ├── guild.py             # Guild data models
│       ├── mission.py           # Mission data models
│       ├── message.py           # Message/channel models
│       ├── trace.py             # Trace record model
│       └── world.py             # World entity models
│
├── agents/                      # Agent YAML definitions
│   ├── spike.yaml
│   ├── jet.yaml
│   ├── faye.yaml
│   ├── ed.yaml
│   └── ein.yaml
│
├── guilds/                      # Guild YAML definitions
│   └── bebop.yaml
│
├── tests/
│   ├── test_agent.py
│   ├── test_negotiation.py
│   ├── test_world.py
│   └── test_sandbox.py
│
└── migrations/                  # Alembic DB migrations
    └── versions/
```

---

## Implementation Phases

### Phase 1: Skeleton (Week 1-2)
- FastAPI app with health check
- Docker Compose: API + Redis + Postgres
- Agent model + YAML loader
- Single agent core loop (perceive→think→act)
- Kimi provider integration
- One tool working (web_search)
- WebSocket connection to Bebop UI
- Basic shared memory (Redis get/set)

### Phase 2: Communication (Week 3-4)
- Channel system (world/mission/guild/main)
- P2P direct messaging between agents
- Message persistence to Postgres
- Real-time events to Bebop UI via WebSocket
- Full trace collector

### Phase 3: Negotiation + Guilds (Week 5-6)
- Consensus protocol
- Auction protocol
- Round-robin with specialization
- Guild creation/join/leave
- Emergent guild formation
- Guild policies enforcement

### Phase 4: World Model (Week 7-8)
- Research pipeline (agent → web_search → extract → store)
- Knowledge graph (entities + relationships)
- Entity resolver (dedup, merge)
- Confidence scoring
- World model query API
- Bebop UI World Map connected to real data

### Phase 5: Evolution + Selection (Week 9-10)
- DNA-Seed evolution tracking
- Efficiency metric calculation
- Agent suspension/reactivation
- Trust level dynamic adjustment
- Agent adaptation logging

### Phase 6: Sandbox + Polish (Week 11-12)
- Sandbox spawn/destroy
- Shadow agent creation
- Isolated Redis instance per sandbox
- Mock external tools
- Full integration with Bebop UI
- Documentation
