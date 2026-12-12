from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        # Later files take priority: backend/.env overrides the repo-root .env.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "LLM Gateway"
    log_level: str = "INFO"
    kodikrouter_api_key: SecretStr = SecretStr("")
    kodikrouter_base_url: str = "https://api.kodikrouter.ru/v1"
    # Upstream HTTP timeouts in seconds.
    upstream_connect_timeout: float = 5.0
    upstream_read_timeout: float = 60.0
    admin_token: SecretStr = SecretStr("")
    key_pepper: SecretStr = SecretStr("")
    database_url: str = "postgresql+asyncpg://gateway:gateway@localhost:5432/gateway"
    cors_origins: list[str] = ["http://localhost:5173"]
    # Relative paths resolve against the working directory (backend/ locally, /app in Docker).
    catalog_path: Path = Path("catalog.yaml")
    # JSON object of deployment name -> fault, injected at startup (demos and testing only).
    faults: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
