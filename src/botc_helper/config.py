from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_root_path: str = ""
    public_base_url: str = ""
    botc_release_sha: str = "dev"
    storage_backend: str = "json"
    data_dir: Path = PROJECT_ROOT / "data"
    static_dir: Path = PROJECT_ROOT / "static"
    room_ttl_hours: float = 12.0
    lobby_ttl_minutes: float = 30.0
    ended_ttl_minutes: float = 30.0
    hard_idle_ttl_hours: float = 12.0
    memory_evict_minutes: float = 15.0
    archive_retention_days: int = 7
    max_rooms: int = 100
    max_ws_per_room: int = 60
    max_ws_total: int = 1000
    ws_pong_timeout_seconds: int = 75
    max_custom_scripts: int = 50
    sweep_interval_seconds: int = 120
    heartbeat_seconds: int = 25
    trust_proxy_headers: bool = False
    dummy_delay_min: float = 3.0
    dummy_delay_max: float = 20.0
    rate_limit_enabled: bool = True

    @field_validator("app_root_path")
    @classmethod
    def _normalize_root_path(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if value and not value.startswith("/"):
            value = "/" + value
        return value

    @field_validator("public_base_url")
    @classmethod
    def _normalize_public_base_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @property
    def scripts_dir(self) -> Path:
        local = self.data_dir / "scripts"
        if local.exists():
            return local
        return PROJECT_ROOT / "data" / "scripts"

    @property
    def catalog_dir(self) -> Path:
        local = self.data_dir / "catalog"
        if local.exists():
            return local
        return PROJECT_ROOT / "data" / "catalog"

    @property
    def wiki_dir(self) -> Path:
        local = self.data_dir / "wiki"
        if local.exists():
            return local
        return PROJECT_ROOT / "data" / "wiki"

    @property
    def runtime_dir(self) -> Path:
        return self.data_dir / "runtime"

    @property
    def rooms_dir(self) -> Path:
        return self.runtime_dir / "rooms"

    @property
    def archive_dir(self) -> Path:
        return self.runtime_dir / "archive"

    @property
    def custom_scripts_dir(self) -> Path:
        return self.runtime_dir / "scripts"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
