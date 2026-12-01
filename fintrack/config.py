"""Configuración centralizada de FINTRACK mediante Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINTRACK_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FINTRACK Intelligence"
    app_version: str = "1.0.0"
    env: str = "development"
    log_level: str = "INFO"

    jwt_secret: str = Field(
        default="fintrack-dev-only-secret-key-replace-in-production-32bytes",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    password_hash_iterations: int = 200_000

    database_url: str = "sqlite:///./data/fintrack.db"
    default_currency: str = "COP"
    default_locale: str = "es-CO"

    receipts_dir: str = "./data/receipts"
    max_receipt_mb: int = 5
    cors_origins: str = "http://localhost:8001,http://127.0.0.1:8001"

    base_dir: Path = Path(__file__).resolve().parent.parent

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_receipt_bytes(self) -> int:
        return self.max_receipt_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
