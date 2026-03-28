"""Real tool implementations — production-ready with actual functionality."""

from __future__ import annotations

import asyncio
import json
import re
import statistics
import subprocess
from collections import Counter
from urllib.parse import quote_plus

import httpx
import structlog

from openguild.tools.registry import Tool

log = structlog.get_logger()


class WebSearchTool(Tool):
    """Web search using DuckDuckGo HTML (no API key needed)."""

    name = "web_search"
    description = "Search the web for information. Returns top results with titles and snippets."
    category = "search"
    color = "#67b7ff"
    parameters = {"type": "object", "properties": {"query": {"type": "string", "description": "Search query"}}, "required": ["query"]}

    def __init__(self):
        self._client = httpx.AsyncClient(
            headers={"User-Agent": "Mozilla/5.0 (compatible; OpenGuild/0.1)"},
            timeout=15.0, follow_redirects=True,
        )

    async def execute(self, params: str | dict) -> str:
        query = params if isinstance(params, str) else params.get("query", "")
        if not query:
            return "[web_search] Error: empty query"
        try:
            url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
            resp = await self._client.get(url)
            resp.raise_for_status()
            html = resp.text
            results = self._parse_results(html)
            if not results:
                return f"[web_search] No results for: {query}"
            output = f"[web_search] Results for '{query}':\n"
            for i, r in enumerate(results[:5], 1):
                output += f"\n{i}. {r['title']}\n   {r['snippet']}\n   {r['url']}\n"
            return output
        except Exception as e:
            return f"[web_search] Error: {e}"

    def _parse_results(self, html: str) -> list[dict]:
        results = []
        # Simple HTML parsing for DuckDuckGo results
        blocks = re.findall(r'class="result__body">(.*?)</div>', html, re.DOTALL)
        if not blocks:
            blocks = re.findall(r'class="links_main">(.*?)</div>', html, re.DOTALL)
        titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', html, re.DOTALL)
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</[atd]', html, re.DOTALL)
        urls = re.findall(r'class="result__url"[^>]*>(.*?)</a>', html, re.DOTALL)

        for i in range(min(len(titles), len(snippets))):
            title = re.sub(r'<[^>]+>', '', titles[i]).strip()
            snippet = re.sub(r'<[^>]+>', '', snippets[i]).strip()
            url = re.sub(r'<[^>]+>', '', urls[i]).strip() if i < len(urls) else ""
            if title:
                results.append({"title": title, "snippet": snippet, "url": url})
        return results


class BrowserTool(Tool):
    """Fetch and extract text from web pages."""

    name = "browser"
    description = "Fetch a web page and extract its text content. Provide a URL to browse."
    category = "browser"
    color = "#5cc4c4"
    parameters = {"type": "object", "properties": {"url": {"type": "string", "description": "URL to fetch"}}, "required": ["url"]}

    def __init__(self):
        self._client = httpx.AsyncClient(
            headers={"User-Agent": "Mozilla/5.0 (compatible; OpenGuild/0.1)"},
            timeout=20.0, follow_redirects=True,
        )

    async def execute(self, params: str | dict) -> str:
        url = params if isinstance(params, str) else params.get("url", "")
        if not url:
            return "[browser] Error: no URL provided"
        if not url.startswith("http"):
            url = "https://" + url
        try:
            resp = await self._client.get(url)
            resp.raise_for_status()
            text = self._extract_text(resp.text)
            if len(text) > 3000:
                text = text[:3000] + "\n... (truncated)"
            return f"[browser] Fetched {url} ({len(resp.text)} bytes):\n\n{text}"
        except Exception as e:
            return f"[browser] Error fetching {url}: {e}"

    def _extract_text(self, html: str) -> str:
        # Remove script/style tags
        html = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', html, flags=re.DOTALL | re.IGNORECASE)
        # Remove HTML tags
        text = re.sub(r'<[^>]+>', ' ', html)
        # Clean whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        # Remove very short lines (likely navigation)
        lines = [l.strip() for l in text.split('.') if len(l.strip()) > 20]
        return '. '.join(lines[:50])


class AnalyzeTool(Tool):
    """Data analysis — cross-correlation, statistics, pattern matching."""

    name = "analyze"
    description = "Run data analysis: statistics, cross-correlation, pattern matching, summarization."
    category = "analysis"
    color = "#9c7bff"
    parameters = {
        "type": "object",
        "properties": {
            "method": {"type": "string", "description": "Analysis method: stats, correlate, patterns, summarize, compare"},
            "data": {"type": "string", "description": "Data to analyze (text, CSV, JSON)"},
        },
        "required": ["method"],
    }

    async def execute(self, params: str | dict) -> str:
        if isinstance(params, str):
            return await self._auto_analyze(params)
        method = params.get("method", "stats")
        data = params.get("data", "")
        try:
            if method == "stats":
                return self._statistics(data)
            elif method == "correlate":
                return self._correlate(data)
            elif method == "patterns":
                return self._find_patterns(data)
            elif method == "summarize":
                return self._summarize(data)
            elif method == "compare":
                return self._compare(data)
            else:
                return await self._auto_analyze(f"{method}: {data}")
        except Exception as e:
            return f"[analyze] Error: {e}"

    async def _auto_analyze(self, text: str) -> str:
        words = text.split()
        return f"[analyze] Auto-analysis of {len(words)} words:\n" \
               f"  Length: {len(text)} chars, {len(words)} words\n" \
               f"  Unique words: {len(set(w.lower() for w in words))}\n" \
               f"  Top terms: {', '.join(w for w, _ in Counter(w.lower() for w in words if len(w) > 3).most_common(5))}"

    def _statistics(self, data: str) -> str:
        numbers = [float(x) for x in re.findall(r'-?\d+\.?\d*', data)]
        if not numbers:
            return "[analyze] No numeric data found"
        return f"[analyze] Statistics:\n" \
               f"  Count: {len(numbers)}\n" \
               f"  Mean: {statistics.mean(numbers):.4f}\n" \
               f"  Median: {statistics.median(numbers):.4f}\n" \
               f"  StdDev: {statistics.stdev(numbers):.4f}" if len(numbers) > 1 else f"  Value: {numbers[0]}\n" \
               f"  Min: {min(numbers)}, Max: {max(numbers)}\n" \
               f"  Sum: {sum(numbers):.4f}"

    def _correlate(self, data: str) -> str:
        lines = [l.strip() for l in data.split("\n") if l.strip()]
        if len(lines) < 2:
            return "[analyze] Need at least 2 data series for correlation"
        # Simple overlap analysis
        sets = [set(re.findall(r'\w+', l.lower())) for l in lines]
        overlap = sets[0].intersection(*sets[1:])
        return f"[analyze] Correlation analysis:\n" \
               f"  Series: {len(lines)}\n" \
               f"  Common terms: {len(overlap)}\n" \
               f"  Overlap: {', '.join(list(overlap)[:10])}\n" \
               f"  Correlation strength: {len(overlap) / max(len(sets[0]), 1) * 100:.1f}%"

    def _find_patterns(self, data: str) -> str:
        # Find repeated patterns
        words = re.findall(r'\b\w{3,}\b', data.lower())
        freq = Counter(words)
        patterns = [(w, c) for w, c in freq.most_common(10) if c > 1]
        ips = re.findall(r'\d+\.\d+\.\d+\.\d+', data)
        emails = re.findall(r'[\w.+-]+@[\w-]+\.[\w.-]+', data)
        dates = re.findall(r'\d{4}-\d{2}-\d{2}', data)
        return f"[analyze] Pattern detection:\n" \
               f"  Repeated terms: {', '.join(f'{w}({c})' for w, c in patterns[:5])}\n" \
               f"  IPs found: {', '.join(set(ips)) or 'none'}\n" \
               f"  Emails: {', '.join(set(emails)) or 'none'}\n" \
               f"  Dates: {', '.join(set(dates)) or 'none'}"

    def _summarize(self, data: str) -> str:
        sentences = re.split(r'[.!?]+', data)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 20]
        word_count = len(data.split())
        return f"[analyze] Summary:\n" \
               f"  Total: {word_count} words, {len(sentences)} sentences\n" \
               f"  Key sentences:\n" + \
               "\n".join(f"  - {s[:100]}" for s in sentences[:3])

    def _compare(self, data: str) -> str:
        parts = data.split("|||")
        if len(parts) < 2:
            parts = data.split("\n\n")
        if len(parts) < 2:
            return "[analyze] Need two sections separated by ||| or blank line"
        a_words = set(re.findall(r'\w+', parts[0].lower()))
        b_words = set(re.findall(r'\w+', parts[1].lower()))
        common = a_words & b_words
        only_a = a_words - b_words
        only_b = b_words - a_words
        return f"[analyze] Comparison:\n" \
               f"  Section A: {len(a_words)} unique terms\n" \
               f"  Section B: {len(b_words)} unique terms\n" \
               f"  Common: {len(common)} ({len(common)/max(len(a_words|b_words),1)*100:.0f}%)\n" \
               f"  Only in A: {', '.join(list(only_a)[:5])}\n" \
               f"  Only in B: {', '.join(list(only_b)[:5])}"


class ResearchTool(Tool):
    """Agent-triggered research that feeds the World Model."""

    name = "research"
    description = "Research a topic and add findings to the shared World Model knowledge graph."
    category = "research"
    color = "#6bd17d"
    parameters = {
        "type": "object",
        "properties": {
            "topic": {"type": "string", "description": "Topic to research"},
            "depth": {"type": "integer", "description": "Research depth 1-3", "default": 1},
            "agent_id": {"type": "string", "description": "Agent performing the research"},
        },
        "required": ["topic"],
    }

    def __init__(self, world_model=None, search_tool=None):
        self._world = world_model
        self._search = search_tool

    async def execute(self, params: str | dict) -> str:
        topic = params if isinstance(params, str) else params.get("topic", "")
        agent_id = "auto" if isinstance(params, str) else params.get("agent_id", "auto")
        if not topic:
            return "[research] Error: no topic"
        if not self._search:
            return f"[research] Search tool not available. Topic noted: {topic}"
        # Search
        search_result = await self._search.execute({"query": topic})
        # Feed into world model
        if self._world:
            result = await self._world.research.process_research(agent_id, topic, search_result)
            return f"[research] Completed research on '{topic}':\n" \
                   f"  Entities discovered: {result.get('entities_added', 0)}\n" \
                   f"  Facts recorded: {result.get('facts_added', 0)}\n" \
                   f"  Source: web_search\n\n{search_result[:500]}"
        return f"[research] Research data for '{topic}':\n{search_result[:1000]}"
