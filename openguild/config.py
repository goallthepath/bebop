"""OpenGuild configuration - all settings from env or .env file."""

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPENGUILD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    host: str = "0.0.0.0"
    port: int = 8741
    log_level: str = "INFO"

    # Redis (hot state: sessions, shared memory, pubsub)
    redis_url: str = "redis://localhost:6379/0"
    redis_sandbox_url: str = "redis://localhost:6380/0"

    # Postgres (cold state: traces, world model, history)
    database_url: str = "postgresql+asyncpg://openguild:openguild@localhost:5432/openguild"

    # LLM Providers
    kimi_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("OPENGUILD_KIMI_API_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY"),
    )
    kimi_base_url: str = Field(
        default="",
        validation_alias=AliasChoices("OPENGUILD_KIMI_BASE_URL", "KIMI_BASE_URL", "MOONSHOT_BASE_URL"),
    )
    kimi_default_model: str = Field(
        default="",
        validation_alias=AliasChoices("OPENGUILD_KIMI_DEFAULT_MODEL", "KIMI_DEFAULT_MODEL"),
    )

    # Agent defaults
    default_trust_level: int = 5
    default_budget_limit: float = 5.0
    efficiency_threshold: float = 0.3  # below this -> suspend
    efficiency_window: int = 10  # last N actions for calculation

    # World Model
    world_confidence_threshold: float = 0.6
    max_research_depth: int = 3

    # Sandbox
    sandbox_ttl: int = 3600  # auto-destroy after seconds
    sandbox_max_instances: int = 3

    @property
    def kimi_api_key_configured(self) -> bool:
        value = self.kimi_api_key.strip()
        return bool(value and value.lower() not in {
            "your_kimi_api_key_here",
            "your_moonshot_api_key_here",
            "changeme",
            "replace_me",
        })

    @property
    def uses_kimi_code_api(self) -> bool:
        explicit_base = self.kimi_base_url.strip().lower()
        if explicit_base:
            return "api.kimi.com/coding" in explicit_base
        return self.kimi_api_key.strip().startswith("sk-kimi-")

    @property
    def effective_kimi_base_url(self) -> str:
        explicit_base = self.kimi_base_url.strip()
        if explicit_base:
            return explicit_base.rstrip("/")
        if self.uses_kimi_code_api:
            return "https://api.kimi.com/coding/v1"
        return "https://api.moonshot.ai/v1"

    @property
    def kimi_public_base_url(self) -> str:
        if self.uses_kimi_code_api:
            return "https://api.kimi.com/coding/"
        return self.effective_kimi_base_url.rstrip("/") + "/"

    @property
    def effective_kimi_default_model(self) -> str:
        explicit_model = self.kimi_default_model.strip()
        if explicit_model:
            return explicit_model
        if self.uses_kimi_code_api:
            return "kimi-for-coding"
        return "kimi-k2.5"

    @property
    def kimi_public_model_id(self) -> str:
        if self.uses_kimi_code_api:
            return "kimi-code"
        return self.effective_kimi_default_model

    def resolve_kimi_model(self, model: str | None) -> str:
        candidate = (model or "").strip() or self.effective_kimi_default_model
        if candidate == "kimi-code" and self.uses_kimi_code_api:
            return "kimi-for-coding"
        return candidate


settings = Settings()
