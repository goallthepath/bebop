"""Provider Registry — multi-provider support with health monitoring and fallback."""

from __future__ import annotations

import structlog

from openguild.providers.base import LLMProvider, KimiProvider, LLMResponse

log = structlog.get_logger()


class ProviderRegistry:
    """Manages multiple LLM providers with health checks and fallback."""

    def __init__(self):
        self._providers: dict[str, LLMProvider] = {}
        self._health_cache: dict[str, dict] = {}
        self._primary: str | None = None

    def register(self, name: str, provider: LLMProvider, primary: bool = False) -> None:
        self._providers[name] = provider
        if primary or self._primary is None:
            self._primary = name
        log.info("provider_registered", name=name, primary=primary)

    def get(self, name: str | None = None) -> LLMProvider | None:
        if name:
            return self._providers.get(name)
        if self._primary:
            return self._providers.get(self._primary)
        return None

    async def complete(self, model: str, provider: str | None = None, **kwargs) -> LLMResponse:
        """Route completion to the right provider with fallback."""
        p = self.get(provider)
        if not p:
            raise ValueError(f"Provider '{provider or self._primary}' not found")
        try:
            return await p.complete(model=model, **kwargs)
        except Exception as e:
            log.error("provider_error", provider=provider, error=str(e))
            # Try fallback
            for name, fallback in self._providers.items():
                if name != (provider or self._primary):
                    try:
                        log.warning("provider_fallback", from_provider=provider, to=name)
                        return await fallback.complete(model=model, **kwargs)
                    except Exception:
                        continue
            raise

    async def health_check_all(self) -> dict[str, dict]:
        results = {}
        for name, provider in self._providers.items():
            results[name] = await provider.health_check()
            self._health_cache[name] = results[name]
        return results

    def list_providers(self) -> list[dict]:
        return [
            {
                "name": name,
                "primary": name == self._primary,
                "health": self._health_cache.get(name, {"status": "unknown"}),
            }
            for name in self._providers
        ]
