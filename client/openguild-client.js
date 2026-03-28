/**
 * OpenGuild WebSocket Connector for Bebop UI
 * 
 * Drop this into the Bebop React app to connect to the backend.
 * Handles: connection, reconnection, typed events, message routing.
 * 
 * Usage:
 *   const guild = new OpenGuildClient("ws://localhost:8741/ws");
 *   guild.on("chat", (msg) => addMessage(msg));
 *   guild.on("agent_status", (data) => updateAgent(data));
 *   guild.send({ type: "chat", channel: "world", content: "Hello" });
 */

class OpenGuildClient {
  constructor(url = "ws://localhost:8741/ws") {
    this.url = url;
    this.ws = null;
    this.listeners = {};
    this.reconnectDelay = 1000;
    this.maxReconnectDelay = 30000;
    this.connected = false;
    this.queue = []; // messages queued while disconnected
    this.connect();
  }

  connect() {
    this.ws = new WebSocket(this.url);

    this.ws.onopen = () => {
      console.log("[OpenGuild] Connected to", this.url);
      this.connected = true;
      this.reconnectDelay = 1000;
      this.emit("connected", {});
      // Flush queue
      while (this.queue.length > 0) {
        this.ws.send(JSON.stringify(this.queue.shift()));
      }
    };

    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        this._route(data);
      } catch (e) {
        console.warn("[OpenGuild] Invalid message:", event.data);
      }
    };

    this.ws.onclose = () => {
      this.connected = false;
      this.emit("disconnected", {});
      console.log("[OpenGuild] Disconnected. Reconnecting in", this.reconnectDelay, "ms");
      setTimeout(() => this.connect(), this.reconnectDelay);
      this.reconnectDelay = Math.min(this.reconnectDelay * 2, this.maxReconnectDelay);
    };

    this.ws.onerror = (err) => {
      console.error("[OpenGuild] WebSocket error:", err);
    };
  }

  // ── Send ──

  send(msg) {
    if (this.connected && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(msg));
    } else {
      this.queue.push(msg);
    }
  }

  chat(channel, content) {
    this.send({ type: "chat", channel, content });
  }

  invoke(agentId, task, channel = "mission") {
    this.send({ type: "invoke", agent_id: agentId, task, channel });
  }

  approve(requestId, approved = true) {
    this.send({ type: "approval", request_id: requestId, approved });
  }

  subscribe(channels) {
    this.send({ type: "subscribe", channels });
  }

  ping() {
    this.send({ type: "ping" });
  }

  // ── Events ──

  on(event, callback) {
    if (!this.listeners[event]) this.listeners[event] = [];
    this.listeners[event].push(callback);
    return () => {
      this.listeners[event] = this.listeners[event].filter(cb => cb !== callback);
    };
  }

  emit(event, data) {
    const cbs = this.listeners[event] || [];
    cbs.forEach(cb => {
      try { cb(data); } catch (e) { console.error("[OpenGuild] Listener error:", e); }
    });
    // Also emit to wildcard listeners
    const wildcards = this.listeners["*"] || [];
    wildcards.forEach(cb => {
      try { cb({ event, data }); } catch (e) {}
    });
  }

  // ── Internal routing ──

  _route(data) {
    const channel = data.channel || "";
    const msgData = data.data || data;

    // Route by channel
    if (channel) {
      this.emit("channel:" + channel, msgData);
    }

    // Route by message type
    if (msgData.type) {
      this.emit(msgData.type, msgData);
    }

    // Generic events
    if (msgData.sender_id) {
      this.emit("chat", msgData);
      this.emit("chat:" + channel, msgData);
    }

    if (msgData.event) {
      this.emit(msgData.event, msgData);
    }

    // Always emit raw
    this.emit("message", data);
  }

  // ── REST API helpers ──

  async api(path, options = {}) {
    const base = this.url.replace("ws://", "http://").replace("wss://", "https://").replace("/ws", "");
    const resp = await fetch(base + "/api" + path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    return resp.json();
  }

  async getAgents() { return this.api("/agents"); }
  async getAgent(id) { return this.api("/agents/" + id); }
  async getGuilds() { return this.api("/guilds"); }
  async getMissions() { return this.api("/missions"); }
  async getTools() { return this.api("/tools"); }
  async getTraces(agentId) { return this.api("/traces" + (agentId ? "?agent_id=" + agentId : "")); }
  async getTraceStats() { return this.api("/traces/stats"); }
  async getEfficiency() { return this.api("/efficiency"); }
  async getWorld() { return this.api("/world"); }
  async getHealth() { return this.api("/health"); }
  async getChannels() { return this.api("/channels"); }
  async getMemory(limit = 20) { return this.api("/memory/recent?limit=" + limit); }
  async searchMemory(q) { return this.api("/memory/search?q=" + encodeURIComponent(q)); }

  async createAgent(data) {
    return this.api("/agents", { method: "POST", body: JSON.stringify(data) });
  }
  async deleteAgent(id) {
    return this.api("/agents/" + id, { method: "DELETE" });
  }
  async invokeAgent(id, task, channel = "mission") {
    return this.api("/agents/" + id + "/invoke", {
      method: "POST", body: JSON.stringify({ task, channel }),
    });
  }
  async createGuild(data) {
    return this.api("/guilds", { method: "POST", body: JSON.stringify(data) });
  }
  async deleteGuild(id) {
    return this.api("/guilds/" + id, { method: "DELETE" });
  }
  async spawnSandbox(agentIds = [], mock = true) {
    return this.api("/sandbox/spawn", {
      method: "POST", body: JSON.stringify({ agent_ids: agentIds, mock_external: mock }),
    });
  }
  async execSandbox(sandboxId, command, agentId = "") {
    return this.api("/sandbox/" + sandboxId + "/exec", {
      method: "POST", body: JSON.stringify({ agent_id: agentId, command }),
    });
  }
  async worldQuery(query, minConfidence = 0) {
    return this.api("/world/query", {
      method: "POST", body: JSON.stringify({ query, min_confidence: minConfidence }),
    });
  }

  disconnect() {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.connected = false;
  }
}

// Export for both module and script usage
if (typeof module !== "undefined") module.exports = OpenGuildClient;
if (typeof window !== "undefined") window.OpenGuildClient = OpenGuildClient;
