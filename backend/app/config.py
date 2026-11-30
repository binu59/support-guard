"""Environment-driven settings. Secrets never live in code."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./supportguard.db"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_max_retries: int = 5
    groq_min_interval_seconds: float = 1.2
    groq_max_tool_rounds: int = 5
    agent_confidence_threshold: float = 0.55
    environment: str = "development"
    log_level: str = "INFO"
    port: int = 8000
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
