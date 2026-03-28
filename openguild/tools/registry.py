"""Tool Registry — central registry with real implementations."""

from __future__ import annotations

import importlib.util
import inspect
import json
from pathlib import Path

import structlog

log = structlog.get_logger()


class Tool:
    """Abstract base tool."""
    name: str = ""
    description: str = ""
    parameters: dict = {}
    category: str = "general"
    color: str = "#8f8b99"
    source: str = "builtin"

    async def execute(self, params) -> str:
        raise NotImplementedError

    def definition(self) -> dict:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}

    def runtime_info(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "color": self.color,
            "source": self.source,
            "class_name": self.__class__.__name__,
            "module": self.__class__.__module__,
            "runtime_loaded": self.source != "builtin",
        }


class RuntimeArtifactTool(Tool):
    """Runtime wrapper for hot-loaded capability modules."""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: dict,
        handler,
        *,
        category: str = "runtime",
        color: str = "#67b7ff",
        source: str = "runtime",
        path: str = "",
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.category = category
        self.color = color
        self.source = source
        self.path = path
        self._handler = handler

    async def execute(self, params) -> str:
        result = self._handler(params)
        if inspect.isawaitable(result):
            result = await result
        if isinstance(result, (dict, list)):
            return json.dumps(result, ensure_ascii=False)
        return str(result)

    def runtime_info(self) -> dict:
        info = super().runtime_info()
        info["path"] = self.path
        return info


class ToolRegistry:
    """Central tool registry — tools registered once, available to all agents."""

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool
        log.info("tool_registered", tool=tool.name)

    def has(self, name: str) -> bool:
        return name in self._tools

    def get_definition(self, name: str) -> dict:
        if name in self._tools:
            return self._tools[name].definition()
        return {}

    async def execute(self, name: str, params) -> str:
        tool = self._tools.get(name)
        if not tool:
            return f"[error] Tool '{name}' not found. Available: {', '.join(self._tools.keys())}"
        try:
            return await tool.execute(params)
        except Exception as e:
            log.error("tool_execution_error", tool=name, error=str(e))
            return f"[error] {name} failed: {e}"

    def register_defaults(self, memory_pool=None, world_model=None) -> None:
        """Register all default OpenGuild tools with real implementations."""
        from openguild.tools.implementations import (
            WebSearchTool, BrowserTool, AnalyzeTool, ResearchTool,
        )

        search = WebSearchTool()
        self.register(search)
        self.register(BrowserTool())
        self.register(AnalyzeTool())
        self.register(ResearchTool(world_model=world_model, search_tool=search))

        # Exec tool (inline — needs careful sandboxing)
        self.register(_ExecTool())
        self.register(_ReadFileTool())
        self.register(_WriteFileTool())

        if memory_pool:
            self.register(_MemoryTool(memory_pool))

    def list_tools(self) -> list[dict]:
        return [t.runtime_info() for t in self._tools.values()]

    def get_all_names(self) -> list[str]:
        return list(self._tools.keys())

    def register_runtime_artifact(self, path: str, capability_name: str, capability_kind: str) -> dict:
        artifact_path = Path(path)
        if not artifact_path.exists():
            return {"loaded": False, "summary": f"Artifact path not found: {path}"}
        if artifact_path.suffix.lower() != ".py":
            return {"loaded": False, "summary": "Only Python runtime artifacts can be hot-loaded"}

        module_name = f"openguild_runtime_{artifact_path.stem.replace('-', '_')}"
        spec = importlib.util.spec_from_file_location(module_name, artifact_path)
        if not spec or not spec.loader:
            return {"loaded": False, "summary": "Failed to create runtime module spec"}

        try:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:
            return {"loaded": False, "summary": f"Runtime load failed: {exc}"}

        tool = self._tool_from_module(module, artifact_path, capability_name, capability_kind)
        if not tool:
            return {"loaded": False, "summary": "No loadable Tool subclass or execute() function exported"}

        self.register(tool)
        return {
            "loaded": True,
            "name": tool.name,
            "category": tool.category,
            "color": tool.color,
            "summary": f"Hot-loaded runtime tool '{tool.name}'",
        }

    def _tool_from_module(self, module, artifact_path: Path, capability_name: str, capability_kind: str) -> Tool | None:
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, Tool) and value is not Tool and value is not RuntimeArtifactTool:
                tool = value()
                if getattr(tool, "category", "general") == "general" and capability_kind:
                    tool.category = capability_kind
                if not getattr(tool, "color", None):
                    tool.color = self._category_color(getattr(tool, "category", capability_kind))
                if getattr(tool, "source", "builtin") == "builtin":
                    tool.source = "runtime"
                return tool

        handler = getattr(module, "execute", None)
        if not callable(handler):
            return None

        spec = getattr(module, "TOOL_SPEC", {}) or {}
        name = spec.get("name") or capability_name
        category = spec.get("category") or capability_kind or "runtime"
        return RuntimeArtifactTool(
            name=name,
            description=spec.get("description") or f"Runtime capability loaded from {artifact_path.name}",
            parameters=spec.get("parameters") or {"type": "object", "properties": {}},
            handler=handler,
            category=category,
            color=spec.get("color") or self._category_color(category),
            path=str(artifact_path),
        )

    def _category_color(self, category: str | None) -> str:
        palette = {
            "search": "#67b7ff",
            "browser": "#5cc4c4",
            "analysis": "#9c7bff",
            "research": "#6bd17d",
            "file": "#dfa030",
            "memory": "#ff7a59",
            "introspection": "#67b7ff",
            "system": "#ff5d73",
            "tool": "#5cc4c4",
            "skill": "#9c7bff",
            "world_model": "#6bd17d",
            "runtime": "#67b7ff",
            "module": "#8f8b99",
            "general": "#8f8b99",
        }
        key = (category or "general").lower()
        if key in palette:
            return palette[key]
        for token, color in palette.items():
            if token in key:
                return color
        return "#8f8b99"


# ── Inline tools that don't need their own file ──

class _ExecTool(Tool):
    name = "exec"
    description = "Execute a shell command (30s timeout, output truncated to 2000 chars)"
    category = "system"
    color = "#ff5d73"
    parameters = {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}

    async def execute(self, params) -> str:
        import asyncio, subprocess
        command = params if isinstance(params, str) else params.get("command", "")
        try:
            proc = await asyncio.create_subprocess_shell(
                command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
            out = stdout.decode()[:2000]
            if stderr:
                out += f"\nSTDERR: {stderr.decode()[:500]}"
            return out or "(no output)"
        except asyncio.TimeoutError:
            return "[exec] Timeout after 30s"
        except Exception as e:
            return f"[exec] Error: {e}"


class _ReadFileTool(Tool):
    name = "read_file"
    description = "Read contents of a file"
    category = "file"
    color = "#dfa030"
    parameters = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}

    async def execute(self, params) -> str:
        path = params if isinstance(params, str) else params.get("path", "")
        try:
            with open(path, "r") as f:
                content = f.read()
            if len(content) > 5000:
                return content[:5000] + f"\n... ({len(content)} total bytes, truncated)"
            return content
        except Exception as e:
            return f"[read_file] Error: {e}"


class _WriteFileTool(Tool):
    name = "write_file"
    description = "Write content to a file"
    category = "file"
    color = "#dfa030"
    parameters = {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}

    async def execute(self, params) -> str:
        if isinstance(params, str):
            return "[write_file] Need {path, content} as dict"
        try:
            with open(params["path"], "w") as f:
                f.write(params["content"])
            return f"[write_file] Written {len(params['content'])} bytes to {params['path']}"
        except Exception as e:
            return f"[write_file] Error: {e}"


class _MemoryTool(Tool):
    name = "memory"
    description = "Read, write, or search the shared memory pool"
    category = "memory"
    color = "#ff7a59"
    parameters = {"type": "object", "properties": {"action": {"type": "string", "enum": ["read", "write", "search"]}, "key": {"type": "string"}, "value": {"type": "string"}}}

    def __init__(self, pool):
        self._pool = pool

    async def execute(self, params) -> str:
        if isinstance(params, str):
            results = await self._pool.search(params)
            return str(results) if results else "(no matches)"
        action = params.get("action", "read")
        key = params.get("key", "")
        if action == "read":
            val = await self._pool.get(key)
            return val or f"(key '{key}' not found)"
        elif action == "write":
            await self._pool.set(key, params.get("value", ""))
            return f"[memory] Written to '{key}'"
        elif action == "search":
            results = await self._pool.search(key)
            return str(results) if results else "(no matches)"
        return f"[memory] Unknown action: {action}"
