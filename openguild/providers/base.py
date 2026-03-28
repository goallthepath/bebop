"""LLM provider abstraction plus Moonshot/Kimi implementation."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog

log = structlog.get_logger()


@dataclass
class ToolCall:
    tool: str = ""
    params: Any = ""
    id: str = ""


@dataclass
class LLMResponse:
    text: str = ""
    reasoning: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    duration_ms: int = 0
    model: str = ""
    provider: str = ""
    assistant_message: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None


class LLMProvider(ABC):
    """Abstract LLM provider interface."""

    @abstractmethod
    async def complete(
        self,
        model: str,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
    ) -> LLMResponse:
        ...

    @abstractmethod
    async def health_check(self) -> dict:
        ...


class KimiProvider(LLMProvider):
    """Kimi provider for both Moonshot chat completions and Kimi Code messages."""

    ANTHROPIC_VERSION = "2023-06-01"

    PRICING = {
        "kimi-code": {"input": 0.0, "output": 0.0},
        "kimi-for-coding": {"input": 0.0, "output": 0.0},
        "kimi-k2.5": {"input": 0.0, "output": 0.0},
        "kimi-k2-thinking": {"input": 0.0, "output": 0.0},
        "kimi-k2-thinking-turbo": {"input": 0.0, "output": 0.0},
        "kimi-k2-turbo-preview": {"input": 0.0, "output": 0.0},
        "kimi-k2-0905-preview": {"input": 0.0, "output": 0.0},
        "kimi-k2-0711-preview": {"input": 0.0, "output": 0.0},
        "moonshot-v1-8k": {"input": 1.0, "output": 2.0},
        "moonshot-v1-32k": {"input": 2.0, "output": 4.0},
        "moonshot-v1-128k": {"input": 6.0, "output": 8.0},
    }

    def __init__(self, api_key: str, base_url: str = "https://api.kimi.com/coding/v1"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._health_cache: dict[str, Any] | None = None
        self._health_cache_at = 0.0
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=120.0,
        )

    async def complete(
        self,
        model: str = "kimi-for-coding",
        system: str = "",
        messages: list[dict] | None = None,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
    ) -> LLMResponse:
        resolved_model = self._resolve_model(model)
        payload_messages = messages or []

        if self._uses_kimi_code_api():
            return await self._complete_via_messages(
                requested_model=model,
                resolved_model=resolved_model,
                system=system,
                messages=payload_messages,
                tools=tools,
            )

        return await self._complete_via_chat_completions(
            requested_model=model,
            resolved_model=resolved_model,
            system=system,
            messages=payload_messages,
            tools=tools,
            temperature=temperature,
        )

    async def health_check(self) -> dict:
        now = time.monotonic()
        if self._health_cache and (now - self._health_cache_at) < 60:
            return self._health_cache

        try:
            start = time.monotonic()
            response = await self.client.get("/models")
            self._raise_for_status(response)
            payload = response.json()
            if self._uses_kimi_code_api():
                probe = await self.client.post(
                    "/messages",
                    json=self._health_probe_body(),
                    headers={"anthropic-version": self.ANTHROPIC_VERSION},
                )
            else:
                probe = await self.client.post("/chat/completions", json=self._health_probe_body())
            self._raise_for_status(probe)
            result = {
                "status": "healthy",
                "latency_ms": int((time.monotonic() - start) * 1000),
                "provider": "kimi",
                "models": len(payload.get("data", [])),
            }
        except Exception as exc:
            result = {"status": "unhealthy", "error": str(exc), "provider": "kimi"}

        self._health_cache = result
        self._health_cache_at = time.monotonic()
        return result

    async def close(self) -> None:
        await self.client.aclose()

    async def _complete_via_messages(
        self,
        requested_model: str,
        resolved_model: str,
        system: str,
        messages: list[dict],
        tools: list[dict] | None,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": resolved_model,
            "max_tokens": 32768 if self._is_kimi_code_model(resolved_model) else 8192,
            "messages": self._normalize_messages_for_anthropic(messages),
        }
        if system:
            body["system"] = system
        if tools:
            body["tools"] = [self._normalize_tool_definition(tool) for tool in tools]

        start = time.monotonic()
        response = await self.client.post(
            "/messages",
            json=body,
            headers={"anthropic-version": self.ANTHROPIC_VERSION},
        )
        duration_ms = int((time.monotonic() - start) * 1000)

        self._raise_for_status(response)
        data = response.json()
        usage = data.get("usage", {})
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        pricing = self.PRICING.get(resolved_model, self.PRICING.get(requested_model, {"input": 0.0, "output": 0.0}))
        cost = (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000

        content = self._normalize_assistant_content(data.get("content", []))
        reasoning = self._extract_reasoning(content)
        tool_calls = self._parse_anthropic_tool_calls(content)

        return LLMResponse(
            text=self._extract_text(content),
            reasoning=reasoning,
            tool_calls=tool_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            duration_ms=duration_ms,
            model=requested_model,
            provider="kimi",
            assistant_message={"role": "assistant", "content": content},
            finish_reason=data.get("stop_reason"),
        )

    async def _complete_via_chat_completions(
        self,
        requested_model: str,
        resolved_model: str,
        system: str,
        messages: list[dict],
        tools: list[dict] | None,
        temperature: float,
    ) -> LLMResponse:
        payload_messages = []
        if system:
            payload_messages.append({"role": "system", "content": system})
        payload_messages.extend(messages)

        body: dict[str, Any] = {
            "model": resolved_model,
            "messages": payload_messages,
        }
        if self._supports_temperature(resolved_model):
            body["temperature"] = temperature
        if tools:
            body["tools"] = [{"type": "function", "function": tool} for tool in tools]

        start = time.monotonic()
        response = await self.client.post("/chat/completions", json=body)
        duration_ms = int((time.monotonic() - start) * 1000)

        self._raise_for_status(response)
        data = response.json()

        choice = data["choices"][0]
        message = choice.get("message", {})
        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        pricing = self.PRICING.get(resolved_model, self.PRICING.get(requested_model, {"input": 0.0, "output": 0.0}))
        cost = (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000

        tool_calls, raw_tool_calls = self._parse_openai_tool_calls(message.get("tool_calls", []))
        assistant_message: dict[str, Any] = {
            "role": message.get("role", "assistant"),
            "content": message.get("content") or "",
        }
        if raw_tool_calls:
            assistant_message["tool_calls"] = raw_tool_calls

        return LLMResponse(
            text=self._normalize_content(message.get("content")),
            reasoning=self._normalize_content(
                message.get("reasoning_content") or choice.get("reasoning_content")
            ),
            tool_calls=tool_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            duration_ms=duration_ms,
            model=requested_model,
            provider="kimi",
            assistant_message=assistant_message,
            finish_reason=choice.get("finish_reason"),
        )

    def _resolve_model(self, model: str) -> str:
        if model == "kimi-code":
            return "kimi-for-coding"
        return model

    def _supports_temperature(self, model: str) -> bool:
        return not (model.startswith("kimi-k2.5") or self._is_kimi_code_model(model))

    def _is_kimi_code_model(self, model: str) -> bool:
        return model in {"kimi-code", "kimi-for-coding"} or self._uses_kimi_code_api()

    def _uses_kimi_code_api(self) -> bool:
        return "api.kimi.com/coding" in self.base_url

    def _health_probe_body(self) -> dict[str, Any]:
        model = "kimi-for-coding" if self._uses_kimi_code_api() else "kimi-k2.5"
        if self._uses_kimi_code_api():
            return {
                "model": model,
                "max_tokens": 16,
                "messages": [{"role": "user", "content": [{"type": "text", "text": "Reply with ok."}]}],
            }

        return {
            "model": model,
            "messages": [{"role": "user", "content": "Reply with ok."}],
            "temperature": 0.0,
        }

    def _normalize_tool_definition(self, tool: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": tool.get("name", ""),
            "description": tool.get("description", ""),
            "input_schema": tool.get("parameters") or {"type": "object", "properties": {}},
        }

    def _normalize_messages_for_anthropic(self, messages: list[dict]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []

        for message in messages:
            role = message.get("role", "user")
            if role == "system":
                continue
            if role == "tool":
                self._append_anthropic_message(
                    normalized,
                    "user",
                    [{
                        "type": "tool_result",
                        "tool_use_id": message.get("tool_call_id") or message.get("id") or message.get("name", "tool"),
                        "content": self._normalize_content(message.get("content")),
                    }],
                )
                continue
            if role == "assistant":
                self._append_anthropic_message(normalized, "assistant", self._assistant_content_from_message(message))
                continue
            self._append_anthropic_message(normalized, "user", self._user_content_from_message(message))

        return normalized

    def _append_anthropic_message(
        self,
        messages: list[dict[str, Any]],
        role: str,
        content_blocks: list[dict[str, Any]],
    ) -> None:
        if not content_blocks:
            return
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"].extend(content_blocks)
        else:
            messages.append({"role": role, "content": content_blocks})

    def _assistant_content_from_message(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        content = message.get("content")

        if isinstance(content, list):
            blocks.extend(self._normalize_assistant_content(content))
        elif content:
            blocks.append({"type": "text", "text": self._normalize_content(content)})

        for index, tool_call in enumerate(message.get("tool_calls", [])):
            function = tool_call.get("function", {})
            blocks.append({
                "type": "tool_use",
                "id": tool_call.get("id") or f"{function.get('name', 'tool')}:{index}",
                "name": function.get("name", ""),
                "input": self._parse_tool_arguments(function.get("arguments", {})),
            })

        return blocks

    def _user_content_from_message(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        content = message.get("content")
        if isinstance(content, list):
            blocks: list[dict[str, Any]] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    blocks.append({"type": "text", "text": str(item.get("text", ""))})
                elif isinstance(item, dict) and item.get("type") == "image":
                    blocks.append(item)
                elif isinstance(item, dict) and "text" in item:
                    blocks.append({"type": "text", "text": str(item["text"])})
                else:
                    blocks.append({"type": "text", "text": self._normalize_content(item)})
            return blocks
        return [{"type": "text", "text": self._normalize_content(content)}]

    def _normalize_assistant_content(self, content: Any) -> list[dict[str, Any]]:
        if isinstance(content, str):
            return [{"type": "text", "text": content}] if content else []
        if not isinstance(content, list):
            return [{"type": "text", "text": self._normalize_content(content)}] if content else []

        normalized: list[dict[str, Any]] = []
        for item in content:
            if not isinstance(item, dict):
                normalized.append({"type": "text", "text": self._normalize_content(item)})
                continue
            item_type = item.get("type")
            if item_type == "text":
                normalized.append({"type": "text", "text": str(item.get("text", ""))})
            elif item_type in {"thinking", "reasoning"}:
                normalized.append({"type": item_type, "thinking": str(item.get("thinking") or item.get("text") or item.get("content") or "")})
            elif item_type == "tool_use":
                normalized.append({
                    "type": "tool_use",
                    "id": item.get("id", ""),
                    "name": item.get("name", ""),
                    "input": item.get("input", {}),
                })
            else:
                normalized.append(item)
        return normalized

    def _extract_text(self, content: list[dict[str, Any]]) -> str:
        return "\n".join(
            str(item.get("text", ""))
            for item in content
            if item.get("type") == "text" and item.get("text")
        )

    def _extract_reasoning(self, content: list[dict[str, Any]]) -> str | None:
        reasoning = [
            str(item.get("thinking") or item.get("text") or item.get("content") or "")
            for item in content
            if item.get("type") in {"thinking", "reasoning"}
        ]
        joined = "\n\n".join(part for part in reasoning if part)
        return joined or None

    def _parse_anthropic_tool_calls(self, content: list[dict[str, Any]]) -> list[ToolCall]:
        parsed: list[ToolCall] = []
        for index, item in enumerate(content):
            if item.get("type") != "tool_use":
                continue
            parsed.append(ToolCall(
                id=item.get("id") or f"{item.get('name', 'tool')}:{index}",
                tool=item.get("name", ""),
                params=item.get("input", {}),
            ))
        return parsed

    def _normalize_content(self, content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                elif isinstance(item, dict) and item.get("type") in {"thinking", "reasoning"}:
                    parts.append(str(item.get("thinking") or item.get("text") or item.get("content") or ""))
                elif isinstance(item, dict) and "text" in item:
                    parts.append(str(item["text"]))
                else:
                    parts.append(str(item))
            return "\n".join(part for part in parts if part)
        return json.dumps(content, ensure_ascii=False)

    def _parse_openai_tool_calls(self, raw_tool_calls: list[dict]) -> tuple[list[ToolCall], list[dict[str, Any]]]:
        parsed: list[ToolCall] = []
        normalized_raw: list[dict[str, Any]] = []

        for index, tool_call in enumerate(raw_tool_calls or []):
            function = tool_call.get("function", {})
            raw_arguments = function.get("arguments", "")
            tool_call_id = tool_call.get("id") or f"{function.get('name', 'tool')}:{index}"
            arguments = raw_arguments if isinstance(raw_arguments, str) else json.dumps(raw_arguments, ensure_ascii=False)

            normalized_raw.append({
                "id": tool_call_id,
                "type": tool_call.get("type", "function"),
                "function": {
                    "name": function.get("name", ""),
                    "arguments": arguments,
                },
            })
            parsed.append(ToolCall(
                id=tool_call_id,
                tool=function.get("name", ""),
                params=self._parse_tool_arguments(raw_arguments),
            ))

        return parsed, normalized_raw

    def _parse_tool_arguments(self, arguments: Any) -> Any:
        if not isinstance(arguments, str):
            return arguments
        stripped = arguments.strip()
        if not stripped:
            return {}
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return arguments

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.is_success:
            return

        detail = response.text
        try:
            payload = response.json()
            error = payload.get("error", payload)
            if isinstance(error, dict):
                detail = error.get("message") or json.dumps(error, ensure_ascii=False)
            elif error:
                detail = str(error)
        except Exception:
            pass

        raise httpx.HTTPStatusError(
            f"{response.status_code} {detail[:500]}",
            request=response.request,
            response=response,
        )
