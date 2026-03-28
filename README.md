# 🚀 OpenGuild

**Peer-to-peer multi-agent framework with emergent guilds and epistemic world model.**

Agents don't work for you. They negotiate, evolve, and build a world.

## Quickstart

```bash
# 1. Clone & configure
cp .env.example .env
# Add your KIMI_API_KEY to .env

# 2. Start everything
docker compose up -d

# 3. Open the Bebop Command Center
open http://localhost:8741

# 4. Or use the API directly
curl http://localhost:8741/api/health
```

## Frontend — Bebop Command Center

The UI lives in `frontend/` and is served by the FastAPI backend at `/`.

- **No build step required** — uses Babel standalone for JSX transpilation
- **Auto-connects** to backend via WebSocket at `ws://localhost:8741/ws`
- **Dual mode** — works with backend (live agents) or standalone (demo mode with simulated agents)
- **Status bar** shows connection state: "Backend ✓" (green) or "Local Mode" (amber)

When connected to the backend:
- Chat messages are sent via WebSocket and forwarded to agents
- Agent responses appear in real-time in the chat
- Agent status, cost, and token counts update live
- Approvals can be granted/denied from the UI

## Architecture

| Layer | Tech | Purpose |
|-------|------|---------|
| Gateway | FastAPI + WebSocket | Single entry point, WS bridge to UI |
| Runtime | Python asyncio | Agent core loop: perceive→think→negotiate→act |
| Communication | Redis PubSub | P2P messaging, 4 channel types |
| Memory | Redis (hot) | Shared memory pool, all agents read/write |
| Persistence | PostgreSQL (cold) | Traces, world model, history |
| Tools | OpenClaw-style | exec, web_search, analyze, browser, memory |
| Provider | Kimi (Moonshot AI) | LLM completions with function calling |

## Key Concepts

### Peer-to-Peer Negotiation
No central supervisor. Agents negotiate directly using:
- **Consensus** — propose → vote → majority wins
- **Auction** — task posted → agents bid → best bid wins  
- **Round-Robin** — routine tasks by specialization

### DNA-Seed + Evolution
Every agent starts with a personality seed (YAML) that evolves through interaction.
Learned preferences, adaptations, and efficiency history are tracked automatically.

### Efficiency-Based Natural Selection
```
efficiency = (tasks_completed × quality) / total_cost
```
Inefficient agents are automatically suspended. Darwin in silicon.

### Epistemic World Model
Agents research the real world and build a shared mental model.
Entities, relationships, and facts with confidence scores.
The Bebop UI World Map visualizes this growing understanding.

### Fluid Guilds
Agents can be in multiple guilds simultaneously.
Guilds can form emergently based on task patterns.
Admin retains override control.

## Agent Definition (3 equal paths)

### YAML
```yaml
# agents/spike.yaml
name: Spike
role: Lead Investigator
dna:
  personality: "Direct, analytical."
  values: [accuracy, thoroughness]
  temperature: 0.3
tools: [web_search, exec, analyze]
trust:
  level: 8
guilds: [bebop]
```

### Python
```python
from openguild.models.agent import AgentConfig, DNASeed

spike = AgentConfig(
    name="Spike",
    role="Lead Investigator",
    dna=DNASeed(personality="Direct, analytical."),
    tools=["web_search", "exec", "analyze"],
)
```

### UI (Bebop Frontend)
Click "+ New Agent" in the Agent view. Fill in fields. Save.
All three methods produce identical runtime agents.

## API

```
GET    /api/health              → System health
GET    /api/agents              → List all agents + state
POST   /api/agents/{id}/invoke  → Send task to agent
GET    /api/tools               → List registered tools
GET    /api/traces              → Query full traces
GET    /api/traces/stats        → Aggregate stats
GET    /api/memory/recent       → Recent shared memory
GET    /api/memory/search?q=    → Search memory
WS     /ws                      → Real-time events
```

## Project Structure

```
openguild/
├── docker-compose.yml       # Redis + Postgres + API
├── frontend/
│   ├── index.html           # Entry point — loads React + Babel + Bebop
│   └── bebop.jsx            # Bebop Command Center (89KB, full UI)
├── client/
│   └── openguild-client.js  # Standalone JS client for custom integrations
├── openguild/
│   ├── main.py              # FastAPI gateway + static serving
│   ├── config.py            # Settings
│   ├── db.py                # SQLAlchemy tables
│   ├── db_repos.py          # Repository pattern for all tables
│   ├── runtime/
│   │   ├── agent.py         # Agent core loop + circuit breaker
│   │   ├── dna.py           # DNA evolution engine
│   │   ├── efficiency.py    # Natural selection system
│   │   ├── loop.py          # Auto-loop, approval manager, rate limiter
│   │   └── recovery.py      # Circuit breaker, retry, health tracker
│   ├── communication/
│   │   ├── bus.py            # Redis PubSub + WS bridge
│   │   ├── channels.py       # Channel lifecycle
│   │   └── negotiation.py    # Consensus/Auction/Round-Robin
│   ├── gateway/
│   │   ├── routes.py         # 40+ REST endpoints
│   │   ├── websocket.py      # WS connection manager
│   │   └── auth.py           # Token-based auth
│   ├── guilds/guild.py       # Guild CRUD + emergent formation
│   ├── memory/
│   │   ├── pool.py           # Redis shared memory
│   │   └── persistence.py    # Redis → Postgres cold storage
│   ├── tools/
│   │   ├── registry.py       # Central tool registry
│   │   └── implementations.py # Real tools: web_search, browser, analyze, research
│   ├── providers/
│   │   ├── base.py           # LLM provider (Kimi)
│   │   └── registry.py       # Multi-provider routing
│   ├── world/model.py        # Epistemic world model + knowledge graph
│   ├── sandbox/manager.py    # Sandbox spawn/destroy/shadow
│   └── traces/collector.py   # Full trace + Postgres persistence
├── agents/                   # Agent YAML definitions (5 agents)
├── guilds/                   # Guild YAML definitions
├── tests/                    # 90 tests
└── migrations/               # Alembic DB migrations
```

## License

MIT
