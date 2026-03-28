const { useEffect, useRef, useState } = React;

let _stylesInjected = false;

function injectStyles() {
  if (_stylesInjected) {
    return;
  }
  _stylesInjected = true;
  try {
    const font = document.createElement("link");
    font.rel = "stylesheet";
    font.href = "https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700;1,9..40,400&family=JetBrains+Mono:wght@400;500;600&display=swap";
    document.head.appendChild(font);

    const style = document.createElement("style");
    style.textContent = "@keyframes fadeUp{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:translateY(0)}} @keyframes fadeIn{from{opacity:0}to{opacity:1}} @keyframes pulse{0%,100%{opacity:.3}50%{opacity:1}} @keyframes spin{to{transform:rotate(360deg)}} @keyframes blink{0%,100%{opacity:1}50%{opacity:0}} @keyframes burn{0%,100%{color:#dfa030}50%{color:#ff6b3a}} @keyframes slideDown{from{opacity:0;transform:translateY(-8px)}to{opacity:1;transform:translateY(0)}} *{box-sizing:border-box;margin:0;padding:0} html,body,#root{background:#09090e;min-height:100vh} body{font-family:'DM Sans',system-ui,sans-serif;color:#e4e2df} ::-webkit-scrollbar{width:4px}::-webkit-scrollbar-track{background:transparent}::-webkit-scrollbar-thumb{background:#ffffff10;border-radius:2px} input::placeholder,textarea::placeholder{color:#5c5a66} button{font-family:'DM Sans',system-ui,sans-serif;border:none;cursor:pointer} select{font-family:'DM Sans',system-ui,sans-serif;background:#15151d;color:#e4e2df;border:1px solid #ffffff0d;border-radius:4px;padding:4px 8px;outline:none;font-size:12px}";
    document.head.appendChild(style);
  } catch (error) {
    console.error(error);
  }
}

const C = {
  bg0: "#09090e",
  bg1: "#0f0f15",
  bg2: "#15151d",
  bg3: "#1c1c26",
  bg4: "#252530",
  red: "#d44454",
  redD: "#d4445412",
  redM: "#d4445430",
  amber: "#dfa030",
  amberD: "#dfa03010",
  blue: "#4a9ec8",
  blueD: "#4a9ec810",
  green: "#3faa7c",
  greenD: "#3faa7c10",
  greenB: "#50d890",
  purple: "#8a6abf",
  purpleD: "#8a6abf10",
  cyan: "#5cc4c4",
  pink: "#d46a8e",
  orange: "#e8713a",
  text: "#e4e2df",
  text2: "#908e9a",
  text3: "#5c5a66",
  text4: "#3a3a46",
  border: "#ffffff06",
  bL: "#ffffff0d",
  bH: "#ffffff16"
};

const FS = "'DM Sans',system-ui,sans-serif";
const FM = "'JetBrains Mono',monospace";
const TOOL_COLORS = {
  web_search: C.blue,
  exec: C.amber,
  read_file: C.green,
  write_file: C.purple,
  analyze: C.pink,
  browser: C.cyan,
  memory: C.purple,
  research: C.orange,
  canvas: C.orange,
  voice: C.green
};
const CAPABILITY_CLASS_COLORS = {
  search: C.blue,
  browser: C.cyan,
  analysis: C.purple,
  research: C.green,
  file: C.amber,
  memory: C.orange,
  introspection: C.blue,
  system: C.red,
  tool: C.cyan,
  "runtime-tool": C.cyan,
  skill: C.purple,
  "runtime-skill": C.purple,
  "agent-skill": C.purple,
  "world-model": C.green,
  world_model: C.green,
  module: C.text2,
  "runtime-module": C.text2
};
const NAV = [
  { id: "chat", icon: "chat", label: "Chat", color: C.blue },
  { id: "agent", icon: "agent", label: "Agent", color: C.red },
  { id: "guild", icon: "guild", label: "Guild", color: C.orange },
  { id: "mission", icon: "mission", label: "Mission", color: C.amber },
  { id: "tools", icon: "tools", label: "Tools", color: C.cyan },
  { id: "skills", icon: "skills", label: "Skills", color: C.purple },
  { id: "world", icon: "world", label: "World", color: C.green },
  { id: "sandbox", icon: "sandbox", label: "Sandbox", color: C.orange }
];

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function cap(value) {
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : "";
}

function formatMoney(value) {
  return "$" + Number(value || 0).toFixed(2);
}

function formatTime(value) {
  if (!value) {
    return "--";
  }
  try {
    return new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch (error) {
    return String(value);
  }
}

function formatUptime(seconds) {
  const total = Math.max(0, Math.round(Number(seconds || 0)));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (hours && minutes) {
    return hours + "h " + minutes + "m";
  }
  if (hours) {
    return hours + "h";
  }
  return minutes + "m";
}

function statusColor(status) {
  const value = String(status || "").toLowerCase();
  if (value === "healthy" || value === "ok" || value === "online" || value === "approved" || value === "connected") {
    return C.green;
  }
  if (value === "busy" || value === "degraded" || value === "pending" || value === "warning" || value === "connecting" || value === "reconnecting") {
    return C.amber;
  }
  if (value === "unhealthy" || value === "error" || value === "failed" || value === "denied" || value === "suspended") {
    return C.red;
  }
  return C.text3;
}

function toolColor(tool) {
  if (tool && tool.color) {
    return tool.color;
  }
  if (tool && tool.category) {
    if (CAPABILITY_CLASS_COLORS[tool.category]) {
      return CAPABILITY_CLASS_COLORS[tool.category];
    }
    const match = Object.keys(CAPABILITY_CLASS_COLORS).find(function(key) { return tool.category.indexOf(key) !== -1; });
    if (match) {
      return CAPABILITY_CLASS_COLORS[match];
    }
  }
  return TOOL_COLORS[tool && tool.name] || C.text2;
}

function capabilityColor(item) {
  if (item && item.color) {
    return item.color;
  }
  const key = item && (item.class || item.kind);
  if (CAPABILITY_CLASS_COLORS[key]) {
    return CAPABILITY_CLASS_COLORS[key];
  }
  const match = Object.keys(CAPABILITY_CLASS_COLORS).find(function(name) { return key && key.indexOf(name) !== -1; });
  return match ? CAPABILITY_CLASS_COLORS[match] : C.text2;
}

function apiBase() {
  return (window.OPENGUILD_API || "/api").replace(/\/$/, "");
}

function wsBase() {
  return window.OPENGUILD_WS || (((window.location.protocol === "https:") ? "wss://" : "ws://") + window.location.host + "/ws");
}

function requestJSON(path, options) {
  return fetch(apiBase() + path, Object.assign({
    headers: { "Content-Type": "application/json" }
  }, options || {})).then(function(response) {
    if (!response.ok) {
      return response.text().then(function(text) {
        throw new Error(text || response.statusText || "Request failed");
      });
    }
    return response.text().then(function(text) {
      if (!text) {
        return [];
      }
      try {
        return JSON.parse(text);
      } catch (error) {
        return [];
      }
    });
  });
}

function dedupeMessages(list) {
  const seen = {};
  const ordered = [];
  asArray(list).forEach(function(item) {
    if (!item || !item.id || seen[item.id]) {
      return;
    }
    seen[item.id] = true;
    ordered.push(item);
  });
  ordered.sort(function(left, right) {
    return new Date(left.timestamp || 0).getTime() - new Date(right.timestamp || 0).getTime();
  });
  return ordered;
}

function senderForMessage(message, agentsById) {
  const sender = agentsById[message.sender_id];
  if (sender) {
    return sender;
  }
  return {
    id: message.sender_id || "system",
    name: message.sender_name || "System",
    color: (message.blocks && message.blocks[0] && message.blocks[0].sc) || C.text2,
    avatar: "◆"
  };
}

function Bd(props) {
  const color = props.color || C.red;
  return (
    <span style={{
      fontFamily: FM,
      fontSize: props.sm ? 8 : 9,
      fontWeight: 500,
      letterSpacing: props.sm ? 0.8 : 1.1,
      textTransform: "uppercase",
      padding: props.sm ? "1px 4px" : "2px 6px",
      borderRadius: 3,
      background: props.outline ? "transparent" : color + "12",
      color: color,
      border: props.outline ? "1px solid " + color + "25" : "none",
      whiteSpace: "nowrap",
      display: "inline-flex",
      alignItems: "center",
      gap: 3
    }}>{props.children}</span>
  );
}

function Dot(props) {
  const color = props.color || C.green;
  const size = props.size || 6;
  return <div style={{ width: size, height: size, borderRadius: "50%", background: color, boxShadow: props.glow ? "0 0 6px " + color + "50" : "none", animation: props.pulse ? "pulse 1.5s infinite" : "none", flexShrink: 0 }} />;
}

function Av(props) {
  if (!props.a) {
    return null;
  }
  const size = props.size || 22;
  return (
    <div style={{
      width: size,
      height: size,
      borderRadius: "50%",
      background: (props.a.color || C.text3) + "12",
      border: "1.5px solid " + (props.a.color || C.text3) + "22",
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
      flexShrink: 0,
      fontSize: size * 0.38
    }}>{props.a.avatar || "?"}</div>
  );
}

function Kbd(props) {
  return <span style={{ fontFamily: FM, fontSize: 8, color: C.text3, background: C.bg4, padding: "1px 4px", borderRadius: 3, border: "1px solid " + C.bH }}>{props.children}</span>;
}

function Btn(props) {
  const background = props.v === "danger" ? C.red + "20" : props.v === "primary" ? C.red : C.bg4;
  const color = props.v === "danger" ? C.red : props.v === "primary" ? "#fff" : C.text;
  return <button onClick={props.onClick} disabled={props.disabled} style={{ padding: props.sm ? "4px 10px" : "6px 14px", borderRadius: 6, background: props.disabled ? C.bg4 : background, color: props.disabled ? C.text4 : color, fontFamily: FS, fontSize: props.sm ? 11 : 12, fontWeight: 500, opacity: props.disabled ? 0.6 : 1 }}>{props.children}</button>;
}

function CtxB(props) {
  const max = Number(props.max || 1);
  const used = Number(props.used || 0);
  const ratio = Math.min(100, Math.round((used / max) * 100));
  const color = ratio > 80 ? C.red : ratio > 50 ? C.amber : C.green;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 3 }}>
      <div style={{ width: props.w || 44, height: 3, background: C.bg4, borderRadius: 2, overflow: "hidden" }}>
        <div style={{ height: "100%", width: ratio + "%", background: color, borderRadius: 2 }} />
      </div>
      <span style={{ fontFamily: FM, fontSize: 8, color: C.text4 }}>{ratio}%</span>
    </div>
  );
}

function NavIc(props) {
  const color = props.color;
  const svgProps = { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none" };
  if (props.type === "chat") return <svg {...svgProps}><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z" stroke={color} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>;
  if (props.type === "agent") return <svg {...svgProps}><path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2" stroke={color} strokeWidth="1.5" /><circle cx="12" cy="7" r="4" stroke={color} strokeWidth="1.5" /></svg>;
  if (props.type === "guild") return <svg {...svgProps}><path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2" stroke={color} strokeWidth="1.5" /><circle cx="9" cy="7" r="4" stroke={color} strokeWidth="1.5" /><path d="M23 21v-2a4 4 0 00-3-3.87" stroke={color} strokeWidth="1.5" /></svg>;
  if (props.type === "mission") return <svg {...svgProps}><polygon points="12,2 15,9 22,9 16.5,14 18.5,21 12,17 5.5,21 7.5,14 2,9 9,9" stroke={color} strokeWidth="1.5" strokeLinejoin="round" /></svg>;
  if (props.type === "tools") return <svg {...svgProps}><path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z" stroke={color} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>;
  if (props.type === "skills") return <svg {...svgProps}><path d="M2 3h6a4 4 0 014 4v14a3 3 0 00-3-3H2z" stroke={color} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /><path d="M22 3h-6a4 4 0 00-4 4v14a3 3 0 013-3h7z" stroke={color} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>;
  if (props.type === "world") return <svg {...svgProps}><circle cx="12" cy="12" r="10" stroke={color} strokeWidth="1.5" /><path d="M2 12h20M12 2a15 15 0 014 10 15 15 0 01-4 10 15 15 0 01-4-10 15 15 0 014-10z" stroke={color} strokeWidth="1.5" /></svg>;
  if (props.type === "sandbox") return <svg {...svgProps}><rect x="3" y="3" width="18" height="18" rx="2" stroke={color} strokeWidth="1.5" /><path d="M3 9h18M9 3v18" stroke={color} strokeWidth="1.5" opacity="0.5" /></svg>;
  return null;
}

function Modal(props) {
  if (!props.open) {
    return null;
  }
  return (
    <div onClick={props.onClose} style={{ position: "fixed", inset: 0, background: "#00000060", zIndex: 100, display: "flex", alignItems: "center", justifyContent: "center", animation: "fadeIn .12s" }}>
      <div onClick={function(event) { event.stopPropagation(); }} style={{ width: props.width || 480, maxHeight: "82vh", background: C.bg2, border: "1px solid " + C.bH, borderRadius: 12, boxShadow: "0 16px 48px #000000a0", overflow: "hidden", display: "flex", flexDirection: "column", animation: "slideDown .15s ease-out" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "11px 16px", borderBottom: "1px solid " + C.bL }}>
          <span style={{ fontFamily: FS, fontSize: 14, fontWeight: 600 }}>{props.title}</span>
          <button onClick={props.onClose} style={{ background: "transparent", color: C.text3, fontSize: 16, padding: 4 }}>×</button>
        </div>
        <div style={{ flex: 1, overflow: "auto", padding: "12px 16px" }}>{props.children}</div>
        {props.footer && <div style={{ padding: "8px 16px", borderTop: "1px solid " + C.bL, display: "flex", justifyContent: "flex-end", gap: 6 }}>{props.footer}</div>}
      </div>
    </div>
  );
}

function Field(props) {
  const inputStyle = { width: "100%", background: C.bg3, color: C.text, border: "1px solid " + C.bL, borderRadius: 4, padding: "5px 8px", fontFamily: FS, fontSize: 12, outline: "none" };
  return (
    <div style={{ marginBottom: 10 }}>
      <label style={{ fontFamily: FM, fontSize: 9, color: C.text4, letterSpacing: 1, textTransform: "uppercase", display: "block", marginBottom: 3 }}>{props.label}</label>
      {props.type === "select" ? (
        <select value={props.value} onChange={function(event) { props.onChange(event.target.value); }}>
          {asArray(props.options).map(function(option) {
            return <option key={option.value || option} value={option.value || option}>{option.label || option}</option>;
          })}
        </select>
      ) : props.type === "toggle" ? (
        <div onClick={function() { props.onChange(!props.value); }} style={{ width: 34, height: 18, borderRadius: 9, background: props.value ? C.red : C.bg4, position: "relative", cursor: "pointer" }}>
          <div style={{ width: 12, height: 12, borderRadius: "50%", background: "#fff", position: "absolute", top: 3, left: props.value ? 18 : 3, transition: "left .2s" }} />
        </div>
      ) : props.type === "textarea" ? (
        <textarea value={props.value} onChange={function(event) { props.onChange(event.target.value); }} rows={props.rows || 2} style={Object.assign({}, inputStyle, { resize: "vertical" })} />
      ) : (
        <input value={props.value} onChange={function(event) { props.onChange(event.target.value); }} type={props.type || "text"} style={inputStyle} />
      )}
    </div>
  );
}

function ToolCallBlock(props) {
  const [open, setOpen] = useState(false);
  const color = TOOL_COLORS[props.tool] || C.text2;
  const params = typeof props.params === "string" ? props.params : JSON.stringify(props.params || {}, null, open ? 2 : 0);
  return (
    <div style={{ background: C.bg1, border: "1px solid " + C.bL, borderRadius: 6, borderLeft: "2px solid " + color + "25", overflow: "hidden" }}>
      <div onClick={function() { setOpen(!open); }} style={{ display: "flex", alignItems: "center", gap: 5, padding: "4px 8px", cursor: "pointer" }}>
        <Bd color={color} sm>{String(props.tool || "tool").replace(/_/g, " ")}</Bd>
        {props.duration && <span style={{ fontFamily: FM, fontSize: 9, color: C.text3 }}>{props.duration}</span>}
        <div style={{ flex: 1 }} />
        <span style={{ color: C.text4, fontSize: 10, display: "inline-block", transform: open ? "rotate(90deg)" : "none", transition: "transform .15s" }}>›</span>
      </div>
      <div style={{ padding: open ? "5px 8px" : "0 8px 4px", fontFamily: FM, fontSize: 10, color: C.text4, whiteSpace: open ? "pre-wrap" : "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{params}</div>
      {open && props.result && <div style={{ padding: "5px 8px", borderTop: "1px solid " + C.border }}><pre style={{ fontFamily: FM, fontSize: 10, color: C.green, lineHeight: 1.5, margin: 0, whiteSpace: "pre-wrap", maxHeight: 120, overflowY: "auto" }}>{props.result}</pre></div>}
    </div>
  );
}

function ThinkBlock(props) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ background: C.purpleD, border: "1px solid " + C.purple + "12", borderRadius: 6, overflow: "hidden" }}>
      <div onClick={function() { setOpen(!open); }} style={{ display: "flex", alignItems: "center", gap: 5, padding: "4px 8px", cursor: "pointer" }}>
        <span style={{ fontSize: 10 }}>🧠</span>
        <span style={{ fontFamily: FS, fontSize: 11, color: C.purple, fontWeight: 500 }}>Reasoning</span>
        <div style={{ flex: 1 }} />
        <span style={{ color: C.text4, fontSize: 10, display: "inline-block", transform: open ? "rotate(90deg)" : "none", transition: "transform .15s" }}>›</span>
      </div>
      {open && <div style={{ padding: "2px 8px 7px", fontFamily: FS, fontSize: 11, color: C.text2, lineHeight: 1.6, fontStyle: "italic", whiteSpace: "pre-wrap" }}>{props.content}</div>}
    </div>
  );
}

function CodeBlk(props) {
  const [copied, setCopied] = useState(false);
  return (
    <div style={{ background: C.bg0, border: "1px solid " + C.bL, borderRadius: 6, overflow: "hidden" }}>
      <div style={{ display: "flex", justifyContent: "space-between", padding: "3px 8px", borderBottom: "1px solid " + C.border, background: C.bg1 }}>
        <span style={{ fontFamily: FM, fontSize: 9, color: C.text3 }}>{props.lang || "text"}</span>
        <button onClick={function() { navigator.clipboard.writeText(props.code || ""); setCopied(true); setTimeout(function() { setCopied(false); }, 1500); }} style={{ fontFamily: FM, fontSize: 9, color: copied ? C.green : C.text4, background: "transparent" }}>{copied ? "done" : "copy"}</button>
      </div>
      <pre style={{ padding: 8, margin: 0, overflowX: "auto", fontFamily: FM, fontSize: 10.5, lineHeight: 1.65, color: C.green, whiteSpace: "pre-wrap" }}>{props.code}</pre>
    </div>
  );
}

function RenderBlock(props) {
  const block = props.block || {};
  const isUser = props.isUser;
  const senderColor = props.senderColor || C.text3;
  if (block.type === "text") {
    return <div style={{ padding: "8px 11px", background: isUser ? senderColor + "0c" : C.bg2, border: "1px solid " + (isUser ? senderColor + "18" : C.bL), borderRadius: isUser ? "10px 3px 10px 10px" : "3px 10px 10px 10px" }}><p style={{ fontFamily: FS, fontSize: 12.5, lineHeight: 1.65, color: C.text, margin: 0, whiteSpace: "pre-wrap" }}>{block.content}</p></div>;
  }
  if (block.type === "tool_call") return <ToolCallBlock tool={block.tool} params={block.params} result={block.result} duration={block.duration} />;
  if (block.type === "thinking") return <ThinkBlock content={block.content} />;
  if (block.type === "code") return <CodeBlk code={block.content} lang={block.lang} />;
  if (block.type === "file") return <div style={{ display: "inline-flex", alignItems: "center", gap: 4, padding: "3px 8px", borderRadius: 5, background: C.bg3, border: "1px solid " + C.bL }}><span style={{ fontSize: 10 }}>📄</span><span style={{ fontFamily: FS, fontSize: 11, color: C.text }}>{block.name}</span>{block.size && <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>{block.size}</span>}</div>;
  if (block.type === "status") {
    const color = block.sc || C.green;
    return <div style={{ display: "flex", alignItems: "center", gap: 5, padding: "5px 9px", background: color + "0a", border: "1px solid " + color + "14", borderRadius: 5 }}><Dot color={color} size={5} pulse /><span style={{ fontFamily: FS, fontSize: 11, color: color }}>{block.content}</span></div>;
  }
  return <div style={{ padding: "8px 11px", background: C.bg2, border: "1px solid " + C.bL, borderRadius: "3px 10px 10px 10px" }}><p style={{ fontFamily: FS, fontSize: 12.5, lineHeight: 1.65, color: C.text, margin: 0, whiteSpace: "pre-wrap" }}>{JSON.stringify(block, null, 2)}</p></div>;
}

function ChatMsg(props) {
  const sender = props.sender;
  const blocks = asArray(props.blocks);
  const isUser = sender && (sender.id === "user" || sender.id === "commander");
  return (
    <div style={{ position: "relative", display: "flex", gap: 7, animation: "fadeUp .2s", alignItems: "flex-start", flexDirection: isUser ? "row-reverse" : "row" }}>
      <Av a={sender} size={24} />
      <div style={{ maxWidth: "82%", display: "flex", flexDirection: "column", gap: 4, alignItems: isUser ? "flex-end" : "flex-start" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 4, flexDirection: isUser ? "row-reverse" : "row" }}>
          <span style={{ fontFamily: FS, fontSize: 11, fontWeight: 600, color: sender.color }}>{sender.name}</span>
          {props.guildTag && <Bd color={props.guildTag.color} sm>{props.guildTag.name}</Bd>}
          {props.model && <Bd color={C.text3} sm>{props.model}</Bd>}
          {props.time && <span style={{ fontFamily: FM, fontSize: 8.5, color: C.text4 }}>{props.time}</span>}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 4, width: "100%" }}>
          {blocks.map(function(block, index) { return <RenderBlock key={index} block={block} isUser={isUser} senderColor={sender.color} />; })}
        </div>
        {props.tokens != null && <span style={{ fontFamily: FM, fontSize: 8, color: C.text4 }}>{props.tokens.toLocaleString() + " tok"}</span>}
      </div>
    </div>
  );
}

function Sparkline(props) {
  const points = props.data || [0, 1];
  const max = Math.max.apply(null, points.concat([1]));
  const width = props.w || 48;
  const height = props.h || 14;
  const path = points.map(function(value, index) {
    const x = index * (width / Math.max(1, points.length - 1));
    const y = height - (value / max) * height;
    return (index === 0 ? "M" : "L") + x + "," + y;
  }).join(" ");
  return <svg width={width} height={height} style={{ display: "block" }}><path d={path} fill="none" stroke={props.color || C.amber} strokeWidth="1.2" /></svg>;
}

function NotifPanel(props) {
  if (!props.open) {
    return null;
  }
  return (
    <div style={{ position: "absolute", top: 34, right: 50, width: 320, background: C.bg2, border: "1px solid " + C.bH, borderRadius: 8, boxShadow: "0 8px 24px #000000a0", zIndex: 50, animation: "slideDown .12s", overflow: "hidden" }}>
      <div style={{ padding: "8px 10px", borderBottom: "1px solid " + C.bL, display: "flex", justifyContent: "space-between" }}>
        <span style={{ fontFamily: FS, fontSize: 12, fontWeight: 600 }}>Notifications</span>
        <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>{props.items.length + " live"}</span>
      </div>
      <div style={{ maxHeight: 260, overflowY: "auto" }}>
        {props.items.length ? props.items.map(function(item) {
          return (
            <div key={item.id} style={{ display: "flex", gap: 6, padding: "7px 10px", borderBottom: "1px solid " + C.border }}>
              <div style={{ width: 18, height: 18, borderRadius: "50%", background: (item.color || C.text3) + "18", border: "1px solid " + (item.color || C.text3) + "25", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, fontSize: 8 }}>{item.icon || "◆"}</div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <p style={{ fontFamily: FS, fontSize: 11, color: C.text, lineHeight: 1.4 }}>{item.text}</p>
                <div style={{ display: "flex", gap: 4, marginTop: 2 }}>
                  <Bd color={item.color || C.text3} sm>{item.tag}</Bd>
                  <span style={{ fontFamily: FM, fontSize: 8, color: C.text4 }}>{item.time}</span>
                </div>
              </div>
            </div>
          );
        }) : <div style={{ padding: 20, textAlign: "center", fontFamily: FS, fontSize: 12, color: C.text3 }}>No live notifications</div>}
      </div>
    </div>
  );
}

function Panel(props) {
  return (
    <div style={{ background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: props.pad || "12px 14px", animation: "fadeUp .2s" }}>
      {props.title && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: props.compact ? 6 : 10 }}>
          <div>
            <div style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>{props.title}</div>
            {props.copy && <div style={{ fontFamily: FS, fontSize: 11, color: C.text3, marginTop: 2 }}>{props.copy}</div>}
          </div>
          {props.right}
        </div>
      )}
      {props.children}
    </div>
  );
}

function EmptyPanel(props) {
  return <div style={{ padding: "16px 12px", border: "1px dashed " + C.bL, borderRadius: 8, textAlign: "center", fontFamily: FS, fontSize: 12, color: C.text3 }}>{props.children}</div>;
}

function ChatView(props) {
  const ref = useRef(null);
  const [draft, setDraft] = useState("");
  const channels = props.channels;
  const messages = props.messages;
  const presence = props.presence;

  useEffect(function() {
    if (ref.current) {
      setTimeout(function() { ref.current.scrollTop = ref.current.scrollHeight; }, 30);
    }
  }, [props.channel, messages.length]);

  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0, minHeight: 0 }}>
      <div style={{ display: "flex", borderBottom: "1px solid " + C.bL, background: C.bg1, padding: "0 8px" }}>
        {channels.map(function(channel) {
          const active = props.channel === channel.id;
          return (
            <button key={channel.id} onClick={function() { props.setChannel(channel.id); }} style={{ padding: "7px 12px", background: active ? C.bg2 : "transparent", color: active ? C.text : C.text3, borderBottom: active ? "2px solid " + channel.color : "2px solid transparent", fontFamily: FS, fontSize: 11, fontWeight: active ? 600 : 400, display: "flex", alignItems: "center", gap: 4 }}>
              <Dot color={channel.color} size={5} />
              {channel.label}
              <span style={{ fontFamily: FM, fontSize: 8, color: C.text4 }}>{channel.message_count || 0}</span>
            </button>
          );
        })}
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 4, padding: "4px 12px", borderBottom: "1px solid " + C.border, background: C.bg1 }}>
        <div style={{ display: "flex", marginRight: 4 }}>
          {presence.slice(0, 6).map(function(agent, index) {
            return <div key={agent.id} title={agent.name} style={{ width: 18, height: 18, borderRadius: "50%", background: agent.color + "18", border: "1.5px solid " + agent.color + "30", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 7, marginLeft: index > 0 ? -4 : 0, zIndex: 10 - index, position: "relative" }}>{agent.avatar}</div>;
          })}
        </div>
        <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>{presence.length + " active senders"}</span>
        <div style={{ flex: 1 }} />
        <button onClick={function() { props.refreshChannel(props.channel); }} style={{ display: "flex", alignItems: "center", gap: 3, padding: "3px 7px", borderRadius: 4, background: C.bg3, color: C.text2, fontFamily: FS, fontSize: 10, border: "1px solid " + C.border }}>Refresh</button>
      </div>
      <div ref={ref} style={{ flex: 1, minHeight: 0, overflowY: "auto", overflowX: "hidden", padding: "12px 14px", display: "flex", flexDirection: "column", gap: 10 }}>
        {messages.length ? messages.map(function(message) {
          return <ChatMsg key={message.id} sender={props.senderForMessage(message)} blocks={message.blocks} time={formatTime(message.timestamp)} model={message.model} tokens={message.tokens} guildTag={message.guildTag} />;
        }) : <EmptyPanel>No real messages in this channel yet.</EmptyPanel>}
      </div>
      <div style={{ padding: "7px 12px 9px" }}>
        <div style={{ background: C.bg1, border: "1px solid " + (draft.trim() ? C.red + "30" : C.bL), borderRadius: 10, display: "flex", alignItems: "flex-end", gap: 5, padding: "6px 6px 6px 11px" }}>
          <button style={{ background: "transparent", color: C.text3, padding: 2, fontSize: 13, flexShrink: 0 }}>+</button>
          <textarea value={draft} onChange={function(event) { setDraft(event.target.value); }} onKeyDown={function(event) { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); props.sendChat(props.channel, draft, function() { setDraft(""); }); } }} placeholder={"Message #" + props.channel} rows={1} style={{ flex: 1, background: "transparent", border: "none", outline: "none", fontFamily: FS, fontSize: 13, color: C.text, resize: "none", lineHeight: 1.5, maxHeight: 80 }} />
          <Bd color={(channels.find(function(item) { return item.id === props.channel; }) || {}).color || C.red} outline sm>{props.channel}</Bd>
          <button onClick={function() { props.sendChat(props.channel, draft, function() { setDraft(""); }); }} style={{ width: 28, height: 28, borderRadius: 7, background: draft.trim() ? C.red : C.bg4, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none"><path d="M5 12h14M12 5l7 7-7 7" stroke={draft.trim() ? "#fff" : C.text3} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", padding: "3px 4px 0" }}>
          <div style={{ display: "flex", gap: 8 }}>
            <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>Real backend</span>
            <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>No demo feed</span>
          </div>
          <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>Enter to send</span>
        </div>
      </div>
    </div>
  );
}

function AgentView(props) {
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
        <h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>Agents</h2>
        <Btn v="primary" onClick={function() { props.onCreate(); }}>+ New Agent</Btn>
      </div>
      {props.agents.length ? props.agents.map(function(agent) {
        return (
          <div key={agent.id} onClick={function() { props.onEdit(agent); }} style={{ background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: "14px 16px", marginBottom: 8, cursor: "pointer", borderTop: "3px solid " + agent.color + "40" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
              <Av a={agent} size={32} />
              <div style={{ flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                  <Dot color={statusColor(agent.status)} size={7} pulse={agent.status === "busy"} glow={agent.status === "online"} />
                  <span style={{ fontFamily: FS, fontSize: 14, fontWeight: 600, color: agent.color }}>{agent.name}</span>
                  <Bd color={statusColor(agent.status)} sm>{agent.status}</Bd>
                  <Bd color={C.text3} sm>{agent.model}</Bd>
                </div>
                <span style={{ fontFamily: FS, fontSize: 11, color: C.text3 }}>{agent.role}</span>
              </div>
              <div style={{ textAlign: "right" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 4, justifyContent: "flex-end" }}>
                  <Sparkline data={[0, agent.session_cost * 0.4, agent.session_cost * 0.7, agent.session_cost]} color={C.amber} w={36} h={12} />
                  <span style={{ fontFamily: FM, fontSize: 14, color: C.amber, fontWeight: 600 }}>{formatMoney(agent.session_cost)}</span>
                </div>
                <CtxB used={agent.session_tokens} max={262144} w={60} />
              </div>
            </div>
            <div style={{ display: "flex", gap: 16, marginBottom: 8, flexWrap: "wrap" }}>
              {[["Health", agent.health + "%", agent.health > 90 ? C.green : agent.health > 40 ? C.amber : C.red], ["Uptime", formatUptime(agent.uptime_seconds), C.text], ["Last", formatTime(agent.last_active), C.text2], ["Budget", formatMoney(agent.permissions && agent.permissions.budget_limit), C.amber], ["Auto", agent.permissions && agent.permissions.auto_approve ? "Y" : "N", agent.permissions && agent.permissions.auto_approve ? C.green : C.red], ["Classified", agent.permissions && agent.permissions.classified_access ? "Y" : "N", agent.permissions && agent.permissions.classified_access ? C.green : C.red]].map(function(item, index) {
                return <div key={index}><span style={{ fontFamily: FM, fontSize: 8, color: C.text4, display: "block" }}>{item[0]}</span><span style={{ fontFamily: FM, fontSize: 12, color: item[2] }}>{item[1]}</span></div>;
              })}
            </div>
            {agent.current_task && <div style={{ padding: "3px 8px", background: C.amberD, borderRadius: 4, borderLeft: "2px solid " + C.amber + "30", marginBottom: 6 }}><span style={{ fontFamily: FS, fontSize: 10.5, color: C.amber }}>⏳ {agent.current_task}</span></div>}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginBottom: 6 }}>
              <div><span style={{ fontFamily: FM, fontSize: 8, color: C.text4, letterSpacing: 1, textTransform: "uppercase", display: "block", marginBottom: 2 }}>Personality</span><span style={{ fontFamily: FS, fontSize: 10.5, color: C.text2, fontStyle: "italic" }}>{agent.personality || "None"}</span></div>
              <div><span style={{ fontFamily: FM, fontSize: 8, color: C.text4, letterSpacing: 1, textTransform: "uppercase", display: "block", marginBottom: 2 }}>Instructions</span><span style={{ fontFamily: FS, fontSize: 10.5, color: C.text2, whiteSpace: "pre-wrap" }}>{agent.instructions || "None"}</span></div>
            </div>
            <div style={{ display: "flex", gap: 3, flexWrap: "wrap", marginBottom: 4 }}>{asArray(agent.skills).map(function(skill) { return <span key={skill} style={{ padding: "2px 6px", background: agent.color + "08", border: "1px solid " + agent.color + "10", borderRadius: 3, fontFamily: FS, fontSize: 9.5, color: C.text2 }}>{skill}</span>; })}</div>
            <div style={{ display: "flex", gap: 2, flexWrap: "wrap", marginBottom: 8 }}>{asArray(agent.tools).map(function(tool) { return <Bd key={tool} color={TOOL_COLORS[tool] || C.text3} sm>{tool.replace(/_/g, " ")}</Bd>; })}</div>
            <div style={{ display: "flex", gap: 6 }}>
              <Btn sm v="primary" onClick={function(event) { event.stopPropagation(); props.onInvoke(agent); }}>Run</Btn>
              {agent.status === "suspended" && <Btn sm onClick={function(event) { event.stopPropagation(); props.onReactivate(agent); }}>Reactivate</Btn>}
            </div>
          </div>
        );
      }) : <EmptyPanel>No live agents loaded.</EmptyPanel>}
    </div>
  );
}

function GuildView(props) {
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
        <h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>Guilds</h2>
        <Btn v="primary" onClick={function() { props.onCreate(); }}>+ New Guild</Btn>
      </div>
      {props.guilds.length ? props.guilds.map(function(guild) {
        const members = props.agents.filter(function(agent) { return asArray(guild.members).indexOf(agent.id) !== -1; });
        return (
          <div key={guild.id} onClick={function() { props.onEdit(guild); }} style={{ background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: "16px", marginBottom: 10, cursor: "pointer", borderTop: "3px solid " + guild.color + "40" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 10 }}>
              <span style={{ fontSize: 24 }}>{guild.avatar}</span>
              <div style={{ flex: 1 }}>
                <span style={{ fontFamily: FS, fontSize: 16, fontWeight: 700, color: guild.color }}>{guild.name}</span>
                <p style={{ fontFamily: FS, fontSize: 12, color: C.text3, marginTop: 3 }}>{guild.description || "No description."}</p>
              </div>
              <div style={{ textAlign: "right" }}>
                <span style={{ fontFamily: FM, fontSize: 16, color: C.amber, fontWeight: 600 }}>{formatMoney(guild.total_cost)}</span><br />
                <span style={{ fontFamily: FM, fontSize: 10, color: C.text3 }}>{guild.member_count + " agents"}</span>
              </div>
            </div>
            <div style={{ padding: "6px 8px", background: C.bg3, borderRadius: 6, marginBottom: 8 }}>
              <span style={{ fontFamily: FM, fontSize: 8, color: C.text4, letterSpacing: 1, textTransform: "uppercase", display: "block", marginBottom: 2 }}>Policy</span>
              <span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>{guild.policy && guild.policy.description ? guild.policy.description : "No policy."}</span>
            </div>
            <div style={{ display: "flex", gap: 16, marginBottom: 8 }}>
              <div><span style={{ fontFamily: FM, fontSize: 8, color: C.text4 }}>Budget</span><br /><span style={{ fontFamily: FM, fontSize: 13, color: C.amber }}>{formatMoney(guild.policy && guild.policy.max_budget)}</span></div>
              <div><span style={{ fontFamily: FM, fontSize: 8, color: C.text4 }}>Approval</span><br /><span style={{ fontFamily: FM, fontSize: 13, color: guild.policy && guild.policy.approval_required ? C.red : C.green }}>{guild.policy && guild.policy.approval_required ? "Required" : "Auto"}</span></div>
            </div>
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
              {members.length ? members.map(function(agent) { return <div key={agent.id} style={{ display: "flex", alignItems: "center", gap: 3, padding: "3px 7px", background: agent.color + "0c", borderRadius: 5, border: "1px solid " + agent.color + "15" }}><Av a={agent} size={16} /><span style={{ fontFamily: FS, fontSize: 10.5, color: agent.color }}>{agent.name}</span><Bd color={statusColor(agent.status)} sm>{agent.status}</Bd></div>; }) : <span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>No members</span>}
            </div>
          </div>
        );
      }) : <EmptyPanel>No guilds returned by the backend.</EmptyPanel>}
    </div>
  );
}

function MissionView(props) {
  const [tab, setTab] = useState(props.missions[0] ? props.missions[0].id : "");
  useEffect(function() {
    if (!tab && props.missions[0]) {
      setTab(props.missions[0].id);
    }
  }, [props.missions, tab]);
  const mission = props.missions.find(function(item) { return item.id === tab; }) || props.missions[0];
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
        <h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>Missions</h2>
        <Btn v="primary" onClick={function() { props.onCreate(); }}>+ New</Btn>
      </div>
      {props.missions.length ? (
        <div>
          <div style={{ display: "flex", gap: 4, marginBottom: 12, flexWrap: "wrap" }}>
            {props.missions.map(function(item) {
              const active = tab === item.id;
              const color = item.status === "completed" ? C.green : item.status === "active" ? C.amber : C.text3;
              return <button key={item.id} onClick={function() { setTab(item.id); }} style={{ padding: "6px 12px", borderRadius: 6, background: active ? color + "14" : C.bg3, border: "1px solid " + (active ? color + "30" : C.border), color: active ? C.text : C.text3, fontFamily: FS, fontSize: 11.5, fontWeight: active ? 600 : 400, display: "flex", alignItems: "center", gap: 4 }}><Dot color={color} size={5} />{item.name}</button>;
            })}
          </div>
          {mission && (
            <div style={{ background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: "14px 16px" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
                <span style={{ fontFamily: FS, fontSize: 15, fontWeight: 600 }}>{mission.name}</span>
                <Bd color={mission.priority === "HIGH" ? C.red : mission.priority === "MED" ? C.amber : C.text3}>{mission.priority || "MED"}</Bd>
                {mission.bounty && <Bd color={C.amber}>{mission.bounty}</Bd>}
                <Btn sm onClick={function() { props.onEdit(mission); }}>edit</Btn>
              </div>
              {asArray(mission.objectives).length ? asArray(mission.objectives).map(function(objective, index) {
                const state = objective.status || objective.s || "pending";
                const label = objective.label || objective.l || "Objective";
                const owner = objective.owner || objective.by || "—";
                return <div key={index} style={{ display: "flex", alignItems: "flex-start", gap: 8, padding: "8px 10px", background: C.bg1, border: "1px solid " + (state === "active" ? C.amber + "25" : C.bL), borderRadius: 6, marginBottom: 4 }}><div style={{ width: 16, height: 16, borderRadius: 3, flexShrink: 0, border: "2px solid " + (state === "done" || state === "completed" ? C.green : state === "active" ? C.amber : C.text4), background: state === "done" || state === "completed" ? C.greenD : "transparent", display: "flex", alignItems: "center", justifyContent: "center" }}>{(state === "done" || state === "completed") && <span style={{ fontSize: 9, color: C.green }}>✓</span>}{state === "active" && <div style={{ width: 5, height: 5, borderRadius: 2, background: C.amber, animation: "pulse 1.5s infinite" }} />}</div><div style={{ flex: 1 }}><span style={{ fontFamily: FS, fontSize: 12, color: state === "done" || state === "completed" ? C.text3 : C.text, textDecoration: state === "done" || state === "completed" ? "line-through" : "none" }}>{label}</span><span style={{ fontFamily: FM, fontSize: 9.5, color: C.text3, marginLeft: 8 }}>→ {owner}</span></div></div>;
              }) : <EmptyPanel>No objectives yet.</EmptyPanel>}
            </div>
          )}
        </div>
      ) : <EmptyPanel>No missions created yet.</EmptyPanel>}
    </div>
  );
}

function ToolsView(props) {
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
        <h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>Tools</h2>
        <Bd color={C.text3}>{props.tools.length + " registered"}</Bd>
      </div>
      <p style={{ fontFamily: FS, fontSize: 12, color: C.text3, marginBottom: 12 }}>Direct registry data from the backend.</p>
      {props.tools.length ? props.tools.map(function(tool) {
        const color = toolColor(tool);
        return <div key={tool.name} style={{ background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: "12px 14px", marginBottom: 6 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4, flexWrap: "wrap" }}>
            <Bd color={color}>{tool.name.replace(/_/g, " ")}</Bd>
            <Bd color={color} sm>{tool["class"] || tool.category || "tool"}</Bd>
            <Bd color={tool.runtime_loaded ? C.green : C.text3} sm>{tool.runtime_loaded ? "live" : (tool.source || "builtin")}</Bd>
            <span style={{ fontFamily: FM, fontSize: 10, color: C.text3 }}>{asArray(tool.assigned_agents).length + " agents"}</span>
          </div>
          <p style={{ fontFamily: FS, fontSize: 11, color: C.text2, marginBottom: 6 }}>{tool.description || "No description."}</p>
          <div style={{ display: "flex", gap: 3, flexWrap: "wrap", marginBottom: 6 }}>
            {asArray(tool.assigned_agents).length ? asArray(tool.assigned_agents).map(function(name) { return <span key={name} style={{ padding: "2px 6px", background: color + "12", borderRadius: 4, fontFamily: FM, fontSize: 9, color: color }}>{name}</span>; }) : <span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>None assigned</span>}
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>Class: {tool.class_name || tool["class"] || "Tool"}</span>
            {tool.module && <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>Module: {tool.module}</span>}
          </div>
        </div>;
      }) : <EmptyPanel>No registered tools.</EmptyPanel>}
    </div>
  );
}

function SkillsView(props) {
  const names = asArray(props.skills).map(function(skill) { return skill.name; });
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
        <h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>Skills & Capabilities</h2>
        <Bd color={C.text3} sm>{names.length + " live skills"}</Bd>
      </div>
      <p style={{ fontFamily: FS, fontSize: 12, color: C.text3, marginBottom: 12 }}>Runtime skills, generated capabilities, and agent-assigned skill classes.</p>
      {props.skills.length ? props.skills.map(function(skill) {
        const color = capabilityColor(skill);
        return <div key={skill.name} style={{ marginBottom: 10, background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: "12px 14px" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6, flexWrap: "wrap" }}>
            <Bd color={color}>{skill.name}</Bd>
            <Bd color={color} sm>{skill["class"] || "skill"}</Bd>
            <Bd color={skill.status === "active" ? C.green : skill.status === "staged" ? C.amber : C.text3} sm>{skill.status || "active"}</Bd>
            {skill.tested && <Bd color={C.green} sm>tested</Bd>}
            {skill.runtime_loaded && <Bd color={C.cyan} sm>live</Bd>}
          </div>
          <div style={{ display: "flex", gap: 3, flexWrap: "wrap", marginBottom: 6 }}>
            {asArray(skill.assigned_agents).length ? asArray(skill.assigned_agents).map(function(name) { return <span key={name} style={{ padding: "2px 6px", background: color + "12", borderRadius: 4, fontFamily: FM, fontSize: 9, color: color }}>{name}</span>; }) : <span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>Unassigned</span>}
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>Source: {skill.source || "agents"}</span>
            {skill.path && <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>Path: {skill.path.split(/[\\/]/).slice(-1)[0]}</span>}
          </div>
        </div>;
      }) : <EmptyPanel>No live skills.</EmptyPanel>}
    </div>
  );
}

function WorldView(props) {
  const cells = asArray(props.world && props.world.export && props.world.export.entities).slice(0, 12).map(function(entity, index) {
    return {
      x: index % 4,
      y: Math.floor(index / 4),
      label: entity.name || entity.id || "Entity",
      color: entity.confidence > 0.8 ? C.green : entity.confidence > 0.4 ? C.amber : C.red,
      type: entity.type || "node",
      confidence: entity.confidence || 0
    };
  });
  const width = 8;
  const height = 6;
  const cell = 64;
  const icons = { gate: "⚡", base: "🏠", relay: "📡", node: "◆" };
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
        <h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>World Map</h2>
        <div style={{ display: "flex", gap: 4 }}><Bd color={C.green} sm>{(props.world && props.world.stats && props.world.stats.entities) || 0} entities</Bd><Bd color={C.text3} sm>{(props.world && props.world.stats && props.world.stats.facts) || 0} facts</Bd></div>
      </div>
      <p style={{ fontFamily: FS, fontSize: 12, color: C.text3, marginBottom: 12 }}>Current world model projection from `/api/world`.</p>
      <div style={{ display: "flex", gap: 16 }}>
        <div style={{ position: "relative", width: width * cell, height: height * cell, background: C.bg1, border: "1px solid " + C.bL, borderRadius: 8, overflow: "hidden", flexShrink: 0 }}>
          {Array.from({ length: width + 1 }).map(function(_, index) { return <div key={"x" + index} style={{ position: "absolute", left: index * cell, top: 0, width: 1, height: "100%", background: C.border }} />; })}
          {Array.from({ length: height + 1 }).map(function(_, index) { return <div key={"y" + index} style={{ position: "absolute", top: index * cell, left: 0, height: 1, width: "100%", background: C.border }} />; })}
          {cells.map(function(item, index) {
            return <div key={index} style={{ position: "absolute", left: item.x * cell + 4, top: item.y * cell + 4, width: cell - 8, height: cell - 8, background: item.color + "14", border: "1.5px solid " + item.color + "30", borderRadius: 6, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}><span style={{ fontSize: 16 }}>{icons[item.type] || "◆"}</span><span style={{ fontFamily: FM, fontSize: 7.5, color: item.color, textAlign: "center", lineHeight: 1.2, marginTop: 2 }}>{item.label}</span></div>;
          })}
          {!cells.length && <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center", padding: 24, textAlign: "center", fontFamily: FS, fontSize: 12, color: C.text3 }}>No world entities yet.</div>}
        </div>
        <div style={{ flex: 1, minWidth: 160 }}>
          <Panel title="World Stats" compact>
            <div style={{ display: "grid", gap: 6 }}>
              {Object.keys((props.world && props.world.stats) || {}).map(function(key) { return <div key={key} style={{ display: "flex", justifyContent: "space-between", gap: 12 }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>{key}</span><span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>{typeof props.world.stats[key] === "object" ? JSON.stringify(props.world.stats[key]) : String(props.world.stats[key])}</span></div>; })}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}

function SandboxView(props) {
  const [command, setCommand] = useState("");
  return (
    <div style={{ flex: 1, overflow: "auto", padding: "16px 20px", animation: "fadeUp .2s" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
        <div><h2 style={{ fontFamily: FS, fontSize: 16, fontWeight: 700 }}>Sandbox</h2><p style={{ fontFamily: FS, fontSize: 11, color: C.text3 }}>Live sandbox manager. No simulated terminal output.</p></div>
        <div style={{ display: "flex", gap: 4 }}><Bd color={C.orange}>ISOLATED</Bd><Btn v="primary" onClick={props.onSpawn}>Spawn</Btn></div>
      </div>
      {props.sandboxes.length ? props.sandboxes.map(function(sandbox) {
        return <div key={sandbox.id} style={{ background: C.bg2, border: "1px solid " + C.bL, borderRadius: 8, padding: "12px 14px", marginBottom: 10 }}><div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}><div><span style={{ fontFamily: FS, fontSize: 13, fontWeight: 600 }}>{sandbox.id}</span><div style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>{formatTime(sandbox.created_at)}</div></div><Btn sm onClick={function() { props.onDestroy(sandbox.id); }}>Destroy</Btn></div><div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>{asArray(sandbox.agent_ids || sandbox.agents).map(function(agentId) { return <Bd key={agentId} color={C.orange} sm>{agentId}</Bd>; })}</div><div style={{ background: C.bg1, border: "1px solid " + C.bL, borderRadius: 6, padding: 8 }}><textarea value={command} onChange={function(event) { setCommand(event.target.value); }} rows={2} placeholder="Run a real sandbox command" style={{ width: "100%", background: "transparent", border: "none", outline: "none", fontFamily: FM, fontSize: 11, color: C.text, resize: "vertical" }} /><div style={{ display: "flex", justifyContent: "flex-end" }}><Btn sm v="primary" onClick={function() { props.onExec(sandbox.id, command); setCommand(""); }} disabled={!command.trim()}>Execute</Btn></div></div></div>;
      }) : <EmptyPanel>No active sandboxes.</EmptyPanel>}
      {props.execLog ? <Panel title="Latest Sandbox Result" copy="Direct output from the backend."><pre style={{ fontFamily: FM, fontSize: 10, lineHeight: 1.6, color: C.text2, whiteSpace: "pre-wrap" }}>{props.execLog}</pre></Panel> : null}
    </div>
  );
}

function SettingsModal(props) {
  const provider = props.config && props.config.models && props.config.models.providers ? props.config.models.providers.kimi : null;
  return (
    <Modal open={props.open} onClose={props.onClose} title="Settings" width={520} footer={<div style={{ display: "flex", gap: 6 }}><Btn onClick={props.onClose}>Close</Btn></div>}>
      <Panel title="Runtime" compact>
        <div style={{ display: "grid", gap: 6 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>API</span><span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>{apiBase()}</span></div>
          <div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>WS</span><span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>{wsBase()}</span></div>
          <div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>Overall</span><Bd color={statusColor(props.health && props.health.system_health && props.health.system_health.overall)}>{(props.health && props.health.system_health && props.health.system_health.overall) || "unknown"}</Bd></div>
        </div>
      </Panel>
      <div style={{ height: 10 }} />
      <Panel title="Kimi Config" compact>
        {provider ? <div style={{ display: "grid", gap: 6 }}><div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>Base URL</span><span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>{provider.baseUrl || provider.base_url}</span></div><div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>API</span><span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>{provider.api || provider.apiFlavor}</span></div><div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>Default Model</span><span style={{ fontFamily: FM, fontSize: 10, color: C.text4 }}>{provider.defaultModel || provider.default_model}</span></div><div style={{ display: "flex", justifyContent: "space-between" }}><span style={{ fontFamily: FS, fontSize: 11, color: C.text2 }}>Configured</span><Bd color={provider.configured ? C.green : C.red}>{provider.configured ? "yes" : "no"}</Bd></div></div> : <EmptyPanel>No config payload available.</EmptyPanel>}
      </Panel>
    </Modal>
  );
}

function AgentModal(props) {
  const source = props.agent || {};
  const [form, setForm] = useState({
    id: source.id || "new",
    name: source.name || "",
    role: source.role || "",
    model: source.model || "kimi-code",
    provider: source.provider || "kimi",
    personality: source.personality || "",
    instructions: source.instructions || "",
    tools: asArray(source.tools).join(", "),
    trust_level: source.trust_level != null ? String(source.trust_level) : "5",
    budget_limit: source.permissions && source.permissions.budget_limit != null ? String(source.permissions.budget_limit) : "5",
    auto_approve: !!(source.permissions && source.permissions.auto_approve),
    classified_access: !!(source.permissions && source.permissions.classified_access),
    guilds: asArray(source.guilds).join(", ")
  });
  useEffect(function() {
    setForm({
      id: source.id || "new",
      name: source.name || "",
      role: source.role || "",
      model: source.model || "kimi-code",
      provider: source.provider || "kimi",
      personality: source.personality || "",
      instructions: source.instructions || "",
      tools: asArray(source.tools).join(", "),
      trust_level: source.trust_level != null ? String(source.trust_level) : "5",
      budget_limit: source.permissions && source.permissions.budget_limit != null ? String(source.permissions.budget_limit) : "5",
      auto_approve: !!(source.permissions && source.permissions.auto_approve),
      classified_access: !!(source.permissions && source.permissions.classified_access),
      guilds: asArray(source.guilds).join(", ")
    });
  }, [source]);
  return (
    <Modal open={!!props.agent} onClose={props.onClose} title={form.id === "new" ? "New Agent" : "Edit " + form.name} footer={<div style={{ display: "flex", gap: 6 }}>{form.id !== "new" && <Btn v="danger" onClick={function() { props.onDelete(form.id); }}>Delete</Btn>}<div style={{ flex: 1 }} /><Btn onClick={props.onClose}>Cancel</Btn><Btn v="primary" onClick={function() { props.onSave(form); }}>Save</Btn></div>}>
      <Field label="Name" value={form.name} onChange={function(value) { setForm(Object.assign({}, form, { name: value })); }} />
      <Field label="Role" value={form.role} onChange={function(value) { setForm(Object.assign({}, form, { role: value })); }} />
      <Field label="Model" value={form.model} onChange={function(value) { setForm(Object.assign({}, form, { model: value })); }} />
      <Field label="Provider" type="select" value={form.provider} onChange={function(value) { setForm(Object.assign({}, form, { provider: value })); }} options={["kimi"]} />
      <Field label="Personality" value={form.personality} onChange={function(value) { setForm(Object.assign({}, form, { personality: value })); }} />
      <Field label="Instructions" type="textarea" rows={4} value={form.instructions} onChange={function(value) { setForm(Object.assign({}, form, { instructions: value })); }} />
      <Field label="Tools (comma separated)" value={form.tools} onChange={function(value) { setForm(Object.assign({}, form, { tools: value })); }} />
      <Field label="Guilds (comma separated)" value={form.guilds} onChange={function(value) { setForm(Object.assign({}, form, { guilds: value })); }} />
      <Field label="Trust Level" type="number" value={form.trust_level} onChange={function(value) { setForm(Object.assign({}, form, { trust_level: value })); }} />
      <Field label="Budget Limit" type="number" value={form.budget_limit} onChange={function(value) { setForm(Object.assign({}, form, { budget_limit: value })); }} />
      <Field label="Auto Approve" type="toggle" value={form.auto_approve} onChange={function(value) { setForm(Object.assign({}, form, { auto_approve: value })); }} />
      <Field label="Classified Access" type="toggle" value={form.classified_access} onChange={function(value) { setForm(Object.assign({}, form, { classified_access: value })); }} />
    </Modal>
  );
}

function GuildModal(props) {
  const source = props.guild || {};
  const [form, setForm] = useState({ id: source.id || "new", name: source.name || "", description: source.description || "", policy_description: source.policy && source.policy.description ? source.policy.description : "", max_budget: source.policy && source.policy.max_budget != null ? String(source.policy.max_budget) : "10", approval_required: !!(source.policy && source.policy.approval_required) });
  useEffect(function() {
    setForm({ id: source.id || "new", name: source.name || "", description: source.description || "", policy_description: source.policy && source.policy.description ? source.policy.description : "", max_budget: source.policy && source.policy.max_budget != null ? String(source.policy.max_budget) : "10", approval_required: !!(source.policy && source.policy.approval_required) });
  }, [source]);
  return (
    <Modal open={!!props.guild} onClose={props.onClose} title={form.id === "new" ? "New Guild" : "Edit " + form.name} footer={<div style={{ display: "flex", gap: 6 }}>{form.id !== "new" && <Btn v="danger" onClick={function() { props.onDelete(form.id); }}>Delete</Btn>}<div style={{ flex: 1 }} /><Btn onClick={props.onClose}>Cancel</Btn><Btn v="primary" onClick={function() { props.onSave(form); }}>Save</Btn></div>}>
      <Field label="Name" value={form.name} onChange={function(value) { setForm(Object.assign({}, form, { name: value })); }} />
      <Field label="Description" type="textarea" value={form.description} onChange={function(value) { setForm(Object.assign({}, form, { description: value })); }} />
      <Field label="Policy" type="textarea" value={form.policy_description} onChange={function(value) { setForm(Object.assign({}, form, { policy_description: value })); }} />
      <Field label="Max Budget" type="number" value={form.max_budget} onChange={function(value) { setForm(Object.assign({}, form, { max_budget: value })); }} />
      <Field label="Approval Required" type="toggle" value={form.approval_required} onChange={function(value) { setForm(Object.assign({}, form, { approval_required: value })); }} />
    </Modal>
  );
}

function MissionModal(props) {
  const source = props.mission || {};
  const [form, setForm] = useState({ id: source.id || "new", name: source.name || "", priority: source.priority || "MED", bounty: source.bounty || "", status: source.status || "planned", objectives: asArray(source.objectives).map(function(item) { return item.label || item.l || ""; }).join("\n") });
  useEffect(function() {
    setForm({ id: source.id || "new", name: source.name || "", priority: source.priority || "MED", bounty: source.bounty || "", status: source.status || "planned", objectives: asArray(source.objectives).map(function(item) { return item.label || item.l || ""; }).join("\n") });
  }, [source]);
  return (
    <Modal open={!!props.mission} onClose={props.onClose} title={form.id === "new" ? "New Mission" : "Edit " + form.name} footer={<div style={{ display: "flex", gap: 6 }}>{form.id !== "new" && <Btn v="danger" onClick={function() { props.onDelete(form.id); }}>Delete</Btn>}<div style={{ flex: 1 }} /><Btn onClick={props.onClose}>Cancel</Btn><Btn v="primary" onClick={function() { props.onSave(form); }}>Save</Btn></div>}>
      <Field label="Name" value={form.name} onChange={function(value) { setForm(Object.assign({}, form, { name: value })); }} />
      <Field label="Priority" type="select" value={form.priority} onChange={function(value) { setForm(Object.assign({}, form, { priority: value })); }} options={["HIGH", "MED", "LOW"]} />
      <Field label="Bounty" value={form.bounty} onChange={function(value) { setForm(Object.assign({}, form, { bounty: value })); }} />
      <Field label="Status" type="select" value={form.status} onChange={function(value) { setForm(Object.assign({}, form, { status: value })); }} options={["planned", "active", "completed"]} />
      <Field label="Objectives (one per line)" type="textarea" rows={6} value={form.objectives} onChange={function(value) { setForm(Object.assign({}, form, { objectives: value })); }} />
    </Modal>
  );
}

function TaskModal(props) {
  const [task, setTask] = useState("");
  useEffect(function() { setTask(""); }, [props.agent]);
  return (
    <Modal open={!!props.agent} onClose={props.onClose} title={props.agent ? "Run " + props.agent.name : "Run Task"} footer={<div style={{ display: "flex", gap: 6 }}><Btn onClick={props.onClose}>Cancel</Btn><Btn v="primary" onClick={function() { props.onRun(task); }}>Queue</Btn></div>}>
      <Field label="Channel" type="select" value={props.channel} onChange={props.setChannel} options={["world", "mission", "guild", "main"]} />
      <Field label="Task" type="textarea" rows={6} value={task} onChange={setTask} />
    </Modal>
  );
}

function CmdPal(props) {
  const [query, setQuery] = useState("");
  const ref = useRef(null);
  useEffect(function() {
    if (props.open && ref.current) {
      ref.current.focus();
    }
    setQuery("");
  }, [props.open]);
  if (!props.open) {
    return null;
  }
  const items = [
    { id: "chat", label: "Chat", icon: "💬" },
    { id: "agent", label: "Agents", icon: "👤" },
    { id: "guild", label: "Guilds", icon: "👥" },
    { id: "mission", label: "Missions", icon: "⭐" },
    { id: "tools", label: "Tools", icon: "🔧" },
    { id: "skills", label: "Skills", icon: "📚" },
    { id: "world", label: "World", icon: "🌍" },
    { id: "sandbox", label: "Sandbox", icon: "🛠" }
  ].filter(function(item) { return !query || item.label.toLowerCase().indexOf(query.toLowerCase()) !== -1; });
  return (
    <div onClick={props.onClose} style={{ position: "fixed", inset: 0, background: "#00000060", zIndex: 100, display: "flex", alignItems: "flex-start", justifyContent: "center", paddingTop: 80, animation: "fadeIn .12s" }}>
      <div onClick={function(event) { event.stopPropagation(); }} style={{ width: 400, background: C.bg2, border: "1px solid " + C.bH, borderRadius: 12, boxShadow: "0 16px 48px #000000a0", overflow: "hidden", animation: "slideDown .15s ease-out" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "12px 14px", borderBottom: "1px solid " + C.bL }}>
          <span style={{ color: C.text3, fontSize: 14 }}>⌘</span>
          <input ref={ref} value={query} onChange={function(event) { setQuery(event.target.value); }} placeholder="Search..." style={{ flex: 1, background: "transparent", border: "none", outline: "none", fontFamily: FS, fontSize: 14, color: C.text }} />
          <Kbd>ESC</Kbd>
        </div>
        <div style={{ maxHeight: 280, overflowY: "auto", padding: 4 }}>
          {items.map(function(item) { return <div key={item.id} onClick={function() { props.onAction(item.id); props.onClose(); }} style={{ display: "flex", alignItems: "center", gap: 8, padding: "7px 10px", borderRadius: 6, cursor: "pointer" }}><span style={{ fontSize: 13, width: 20, textAlign: "center" }}>{item.icon}</span><span style={{ fontFamily: FS, fontSize: 12.5, color: C.text, flex: 1 }}>{item.label}</span></div>; })}
          {!items.length && <div style={{ padding: 20, textAlign: "center", fontFamily: FS, fontSize: 12, color: C.text3 }}>No results</div>}
        </div>
      </div>
    </div>
  );
}

function BebopV6() {
  injectStyles();

  const [view, setView] = useState("chat");
  const [channel, setChannel] = useState("world");
  const [loading, setLoading] = useState(true);
  const [syncError, setSyncError] = useState("");
  const [connectionState, setConnectionState] = useState("connecting");
  const [snapshot, setSnapshot] = useState({ health: {}, providers: [], config: {}, agents: [], guilds: [], missions: [], tools: [], skills: [], approvals: [], world: null, sandboxes: [], channels: [] });
  const [messagesByChannel, setMessagesByChannel] = useState({});
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [editAgent, setEditAgent] = useState(null);
  const [editGuild, setEditGuild] = useState(null);
  const [editMission, setEditMission] = useState(null);
  const [taskAgent, setTaskAgent] = useState(null);
  const [taskChannel, setTaskChannel] = useState("mission");
  const [execLog, setExecLog] = useState("");
  const wsRef = useRef(null);

  function normalizeCollection(value) {
    if (Array.isArray(value)) {
      return value;
    }
    if (value && typeof value === "object" && value.id) {
      return [value];
    }
    return [];
  }

  function agentsById() {
    const map = {};
    snapshot.agents.forEach(function(agent) { map[agent.id] = agent; });
    return map;
  }

  function guildsById() {
    const map = {};
    snapshot.guilds.forEach(function(guild) { map[guild.id] = guild; });
    return map;
  }

  function loadHistory(targetChannel) {
    return requestJSON("/chat/" + targetChannel + "/history").then(function(history) {
      setMessagesByChannel(function(current) {
        const next = Object.assign({}, current);
        next[targetChannel] = dedupeMessages(normalizeCollection(history));
        return next;
      });
    });
  }

  function refreshAll(includeHistory) {
    return Promise.allSettled([
      requestJSON("/health"),
      requestJSON("/providers"),
      requestJSON("/config"),
      requestJSON("/agents"),
      requestJSON("/guilds"),
      requestJSON("/missions"),
      requestJSON("/tools"),
      requestJSON("/skills"),
      requestJSON("/approvals"),
      requestJSON("/world"),
      requestJSON("/sandbox"),
      requestJSON("/channels")
    ]).then(function(results) {
      const values = results.map(function(item) { return item.status === "fulfilled" ? item.value : null; });
      const nextSnapshot = {
        health: values[0] || {},
        providers: normalizeCollection(values[1]),
        config: values[2] || {},
        agents: normalizeCollection(values[3]),
        guilds: normalizeCollection(values[4]),
        missions: normalizeCollection(values[5]),
        tools: normalizeCollection(values[6]),
        skills: normalizeCollection(values[7]),
        approvals: normalizeCollection(values[8]),
        world: values[9] || null,
        sandboxes: normalizeCollection(values[10]),
        channels: normalizeCollection(values[11])
      };
      setSnapshot(nextSnapshot);
      if (!nextSnapshot.channels.find(function(item) { return item.id === channel; }) && nextSnapshot.channels[0]) {
        setChannel(nextSnapshot.channels[0].id);
      }
      const firstFailure = results.find(function(item) { return item.status === "rejected"; });
      setSyncError(firstFailure ? String(firstFailure.reason && firstFailure.reason.message ? firstFailure.reason.message : firstFailure.reason) : "");
      if (includeHistory) {
        return Promise.all(nextSnapshot.channels.map(function(item) { return loadHistory(item.id); }));
      }
      return null;
    }).finally(function() {
      setLoading(false);
    });
  }

  useEffect(function() {
    refreshAll(true);
  }, []);

  useEffect(function() {
    const ws = new WebSocket(wsBase());
    wsRef.current = ws;
    setConnectionState("connecting");
    ws.onopen = function() { setConnectionState("connected"); };
    ws.onerror = function() { setConnectionState("error"); };
    ws.onclose = function() { setConnectionState("reconnecting"); };
    ws.onmessage = function(event) {
      try {
        const payload = JSON.parse(event.data);
        if (payload && payload.channel && payload.data && payload.data.id) {
          setMessagesByChannel(function(current) {
            const next = Object.assign({}, current);
            next[payload.channel] = dedupeMessages(asArray(next[payload.channel]).concat([payload.data])).slice(-150);
            return next;
          });
        }
      } catch (error) {
        setSyncError(String(error.message || error));
      }
    };
    return function() {
      ws.close();
    };
  }, []);

  useEffect(function() {
    function handler(event) {
      if ((event.metaKey || event.ctrlKey) && event.key === "k") {
        event.preventDefault();
        setCmdOpen(true);
      }
      if ((event.metaKey || event.ctrlKey) && event.key === ",") {
        event.preventDefault();
        setSettingsOpen(true);
      }
      if (event.key === "Escape") {
        setCmdOpen(false);
        setSettingsOpen(false);
        setNotifOpen(false);
      }
    }
    window.addEventListener("keydown", handler);
    return function() { window.removeEventListener("keydown", handler); };
  }, []);

  function sendChat(targetChannel, content, onDone) {
    if (!content.trim()) {
      return;
    }
    requestJSON("/chat", { method: "POST", body: JSON.stringify({ content: content.trim(), channel: targetChannel }) }).then(function() {
      if (typeof onDone === "function") {
        onDone();
      }
      return loadHistory(targetChannel);
    }).catch(function(error) {
      setSyncError(String(error.message || error));
    });
  }

  function saveAgent(form) {
    const payload = {
      name: form.name,
      role: form.role,
      model: form.model,
      provider: form.provider,
      personality: form.personality,
      instructions: form.instructions,
      tools: form.tools.split(",").map(function(item) { return item.trim(); }).filter(Boolean),
      trust_level: Number(form.trust_level || 5),
      budget_limit: Number(form.budget_limit || 0),
      auto_approve: !!form.auto_approve,
      classified_access: !!form.classified_access,
      guilds: form.guilds.split(",").map(function(item) { return item.trim(); }).filter(Boolean)
    };
    const request = form.id === "new" ? requestJSON("/agents", { method: "POST", body: JSON.stringify(payload) }) : requestJSON("/agents/" + form.id, { method: "PUT", body: JSON.stringify(payload) });
    request.then(function() { setEditAgent(null); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); });
  }

  function saveGuild(form) {
    const payload = { name: form.name, description: form.description, policy_description: form.policy_description, max_budget: Number(form.max_budget || 0), approval_required: !!form.approval_required };
    const request = form.id === "new" ? requestJSON("/guilds", { method: "POST", body: JSON.stringify(payload) }) : requestJSON("/guilds/" + form.id, { method: "PUT", body: JSON.stringify(payload) });
    request.then(function() { setEditGuild(null); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); });
  }

  function saveMission(form) {
    const objectives = form.objectives.split("\n").map(function(item) { return item.trim(); }).filter(Boolean);
    const payload = { name: form.name, priority: form.priority, bounty: form.bounty, status: form.status, objectives: objectives };
    const request = form.id === "new" ? requestJSON("/missions", { method: "POST", body: JSON.stringify(payload) }) : requestJSON("/missions/" + form.id, { method: "PUT", body: JSON.stringify(payload) });
    request.then(function() { setEditMission(null); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); });
  }

  function notifications() {
    const items = [];
    asArray(snapshot.health && snapshot.health.system_health && snapshot.health.system_health.recent_errors).slice(0, 5).forEach(function(item, index) {
      items.push({ id: "err-" + index, text: item.component + ": " + item.error, tag: "error", time: formatTime(item.timestamp), color: C.red, icon: "!" });
    });
    snapshot.approvals.forEach(function(item) {
      items.push({ id: item.id, text: item.agent_id + " requests approval", tag: "approval", time: formatTime(item.created_at), color: C.amber, icon: "?" });
    });
    snapshot.providers.forEach(function(provider) {
      if (provider.health && provider.health.status && provider.health.status !== "healthy") {
        items.push({ id: "provider-" + provider.name, text: provider.name + " is " + provider.health.status, tag: "provider", time: "now", color: statusColor(provider.health.status), icon: "P" });
      }
    });
    return items.slice(0, 10);
  }

  const agentMap = agentsById();
  const guildMap = guildsById();
  const channelMessages = asArray(messagesByChannel[channel]);
  const channelPresence = channelMessages.map(function(message) { return agentMap[message.sender_id]; }).filter(Boolean).filter(function(value, index, list) { return list.findIndex(function(item) { return item.id === value.id; }) === index; });
  const totalTokens = snapshot.agents.reduce(function(sum, agent) { return sum + Number(agent.session_tokens || 0); }, 0);
  const totalCost = snapshot.agents.reduce(function(sum, agent) { return sum + Number(agent.session_cost || 0); }, 0);
  const busyCount = snapshot.agents.filter(function(agent) { return agent.status === "busy"; }).length;

  function renderView() {
    if (view === "chat") return <ChatView channel={channel} setChannel={setChannel} channels={snapshot.channels} messages={channelMessages} presence={channelPresence} senderForMessage={function(message) { return senderForMessage(message, agentMap); }} refreshChannel={loadHistory} sendChat={sendChat} />;
    if (view === "agent") return <AgentView agents={snapshot.agents} onCreate={function() { setEditAgent({ id: "new", permissions: {} }); }} onEdit={setEditAgent} onInvoke={function(agent) { setTaskAgent(agent); setTaskChannel("mission"); }} onReactivate={function(agent) { requestJSON("/agents/" + agent.id + "/reactivate", { method: "POST" }).then(function() { return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} />;
    if (view === "guild") return <GuildView guilds={snapshot.guilds} agents={snapshot.agents} onCreate={function() { setEditGuild({ id: "new", policy: {} }); }} onEdit={setEditGuild} />;
    if (view === "mission") return <MissionView missions={snapshot.missions} onCreate={function() { setEditMission({ id: "new", objectives: [] }); }} onEdit={setEditMission} />;
    if (view === "tools") return <ToolsView tools={snapshot.tools} />;
    if (view === "skills") return <SkillsView agents={snapshot.agents} skills={snapshot.skills} />;
    if (view === "world") return <WorldView world={snapshot.world} />;
    return <SandboxView sandboxes={snapshot.sandboxes} execLog={execLog} onSpawn={function() { requestJSON("/sandbox/spawn", { method: "POST", body: JSON.stringify({ agent_ids: [], mock_external: true, ttl: 3600 }) }).then(function() { return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} onDestroy={function(id) { requestJSON("/sandbox/" + id, { method: "DELETE" }).then(function() { return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} onExec={function(id, command) { if (!command.trim()) { return; } requestJSON("/sandbox/" + id + "/exec", { method: "POST", body: JSON.stringify({ agent_id: "", command: command }) }).then(function(result) { setExecLog(JSON.stringify(result, null, 2)); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} />;
  }

  return (
    <div style={{ display: "flex", height: "100vh", background: C.bg0, fontFamily: FS, color: C.text, overflow: "hidden" }}>
      <AgentModal agent={editAgent} onClose={function() { setEditAgent(null); }} onSave={saveAgent} onDelete={function(id) { requestJSON("/agents/" + id, { method: "DELETE" }).then(function() { setEditAgent(null); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} />
      <GuildModal guild={editGuild} onClose={function() { setEditGuild(null); }} onSave={saveGuild} onDelete={function(id) { requestJSON("/guilds/" + id, { method: "DELETE" }).then(function() { setEditGuild(null); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} />
      <MissionModal mission={editMission} onClose={function() { setEditMission(null); }} onSave={saveMission} onDelete={function(id) { requestJSON("/missions/" + id, { method: "DELETE" }).then(function() { setEditMission(null); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} />
      <TaskModal agent={taskAgent} channel={taskChannel} setChannel={setTaskChannel} onClose={function() { setTaskAgent(null); }} onRun={function(task) { if (!taskAgent || !task.trim()) { return; } requestJSON("/agents/" + taskAgent.id + "/invoke", { method: "POST", body: JSON.stringify({ task: task, channel: taskChannel }) }).then(function() { setTaskAgent(null); setView("chat"); setChannel(taskChannel); return refreshAll(false); }).catch(function(error) { setSyncError(String(error.message || error)); }); }} />
      <SettingsModal open={settingsOpen} onClose={function() { setSettingsOpen(false); }} config={snapshot.config} health={snapshot.health} />
      <CmdPal open={cmdOpen} onClose={function() { setCmdOpen(false); }} onAction={setView} />
      <div style={{ width: 64, background: C.bg1, borderRight: "1px solid " + C.border, display: "flex", flexDirection: "column", alignItems: "center", padding: "10px 0", gap: 1, flexShrink: 0 }}>
        <div onClick={function() { setCmdOpen(true); }} title="Bebop" style={{ width: 36, height: 36, borderRadius: 10, background: C.redD, border: "1px solid " + C.redM, display: "flex", alignItems: "center", justifyContent: "center", marginBottom: 4, fontSize: 16, cursor: "pointer" }}>🚀</div>
        <div style={{ width: 24, height: 1, background: C.border, margin: "4px 0 6px" }} />
        {NAV.map(function(item) { const active = view === item.id; return <div key={item.id} onClick={function() { setView(item.id); }} title={item.label} style={{ width: 48, display: "flex", flexDirection: "column", alignItems: "center", gap: 2, padding: "6px 0 5px", borderRadius: 8, cursor: "pointer", background: active ? item.color + "10" : "transparent", border: "1.5px solid " + (active ? item.color + "28" : "transparent"), transition: "all .12s" }}><NavIc type={item.icon} color={active ? item.color : C.text3} /><span style={{ fontFamily: FM, fontSize: 7.5, letterSpacing: 0.5, color: active ? item.color : C.text4 }}>{item.label}</span></div>; })}
        <div style={{ flex: 1 }} />
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 2, padding: "6px 0", borderTop: "1px solid " + C.border, width: "100%" }}><div style={{ display: "flex", alignItems: "center", gap: 2 }}><Dot color={statusColor(connectionState)} size={4} glow /><span style={{ fontFamily: FM, fontSize: 7.5, color: statusColor(connectionState) }}>{cap(connectionState)}</span></div>{busyCount > 0 && <span style={{ fontFamily: FM, fontSize: 7.5, color: C.amber }}>{busyCount + " busy"}</span>}<span style={{ fontFamily: FM, fontSize: 9, color: C.amber, animation: "burn 3s infinite" }}>{formatMoney(totalCost)}</span></div>
        <button onClick={function() { setSettingsOpen(true); }} style={{ background: "transparent", color: C.text3, fontSize: 14, padding: 4, marginBottom: 4 }}>⚙</button>
        <Av a={{ avatar: "🫷", color: C.pink }} size={24} />
      </div>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0, minHeight: 0 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "5px 14px", borderBottom: "1px solid " + C.bL, background: C.bg1, height: 34, flexShrink: 0, position: "relative" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}><span style={{ fontFamily: FS, fontSize: 13, fontWeight: 600 }}>{cap(view)}</span>{view === "sandbox" && <Bd color={C.orange} sm>ISOLATED</Bd>}{view === "world" && <Bd color={C.green} sm>AUTONOMOUS</Bd>}{view === "agent" && <Bd color={C.red} sm>{snapshot.agents.length}</Bd>}{view === "guild" && <Bd color={C.orange} sm>{snapshot.guilds.length}</Bd>}</div>
          <div style={{ display: "flex", alignItems: "center", gap: 5 }}>{loading && <span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>syncing</span>}<span style={{ fontFamily: FM, fontSize: 9, color: C.text4 }}>{(totalTokens / 1000).toFixed(1) + "k"}</span><span style={{ fontFamily: FM, fontSize: 9, color: C.amber }}>{formatMoney(totalCost)}</span><button onClick={function() { setNotifOpen(!notifOpen); }} style={{ position: "relative", width: 24, height: 24, borderRadius: 6, background: notifOpen ? C.bg4 : "transparent", display: "flex", alignItems: "center", justifyContent: "center", color: C.text3, fontSize: 12 }}>🔔{notifications().length > 0 && <div style={{ position: "absolute", top: 2, right: 2, width: 7, height: 7, borderRadius: 4, background: C.red }} />}</button><NotifPanel open={notifOpen} items={notifications()} /><Kbd>CTRL+K</Kbd></div>
        </div>
        {syncError && <div style={{ padding: "8px 14px", background: C.redD, borderBottom: "1px solid " + C.redM, fontFamily: FM, fontSize: 10, color: C.red }}>{syncError}</div>}
        {renderView()}
        <div style={{ display: "flex", alignItems: "center", background: C.bg1, borderTop: "1px solid " + C.border, height: 20, flexShrink: 0, padding: "0 2px" }}>{[{ l: connectionState, c: statusColor(connectionState), dot: true }, { l: snapshot.agents.length + " agents", c: C.text3 }, { l: snapshot.guilds.length + " guilds", c: C.orange }, { l: snapshot.channels.length + " channels", c: C.text3 }, { l: formatMoney(totalCost), c: C.amber }, { l: (snapshot.config && snapshot.config.models && snapshot.config.models.providers && snapshot.config.models.providers.kimi && (snapshot.config.models.providers.kimi.defaultModel || snapshot.config.models.providers.kimi.default_model)) || "kimi-code", c: C.red }].map(function(item, index) { return <div key={index} style={{ display: "flex", alignItems: "center", gap: 3, padding: "0 5px", height: "100%", borderRight: "1px solid " + C.border }}>{item.dot && <Dot color={item.c} size={4} glow />}<span style={{ fontFamily: FM, fontSize: 8, color: item.c }}>{item.l}</span></div>; })}</div>
      </div>
    </div>
  );
}

window.__BebopV6 = BebopV6;
