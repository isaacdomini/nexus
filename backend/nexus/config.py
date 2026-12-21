from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://nexus:nexus@localhost:5432/nexus"
    nexus_admin_password: str = "admin"
    nexus_session_secret: str = "dev-session-secret-change-me"
    nexus_public_url: str = "https://nexus.isaacdomini.com"
    nexus_static_dir: str = "/app/static"

    embedding_mode: str = "fastembed"  # "fastembed" or "hash" (for fast unit tests)
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    fastembed_cache_path: str = "/data/models"

    session_cookie_name: str = "nexus_session"
    session_ttl_seconds: int = 60 * 60 * 24 * 14  # 14 days
    webhook_timeout_seconds: float = 10.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
