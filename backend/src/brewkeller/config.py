from __future__ import annotations

from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class Settings(BaseSettings):
    """Central application configuration (configurable via BREWKELLER_* or legacy BREWFORGE_* env vars)."""

    model_config = SettingsConfigDict(
        env_prefix="BREWKELLER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "BrewKeller"
    app_version: str = "0.3.0"
    debug: bool = False

    # SQLAlchemy async URL – defaults to SQLite, swappable for PostgreSQL / MySQL / MariaDB
    database_url: str = "sqlite+aiosqlite:///./brewkeller.sqlite3"
    database_echo: bool = False

    # Authentication (enabled by default – for LAN & VPS)
    auth_enabled: bool = True
    secret_key: str = "brewkeller-dev-secret-change-in-production-please"
    token_expire_hours: int = 24 * 14  # 14 days for convenient use on brew day / mobile devices

    # Public base URL for QR codes (e.g. https://brew.example.com) – empty = current browser origin
    public_base_url: str = ""

    # Optional: directory containing the built frontend (for single-container Docker)
    static_dir: str = ""

    # Demo data seeding on startup is optional (default false – loadable via setup/settings)
    seed_demo_data: bool = False

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Support BREWKELLER_* as primary env prefix with automatic fallback to legacy BREWFORGE_*."""
        legacy_env = EnvSettingsSource(settings_cls, env_prefix="BREWFORGE_")
        legacy_dotenv = DotEnvSettingsSource(
            settings_cls,
            env_file=cls.model_config.get("env_file"),
            env_file_encoding=cls.model_config.get("env_file_encoding"),
            env_prefix="BREWFORGE_",
        )
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            legacy_env,
            legacy_dotenv,
            file_secret_settings,
        )


settings = Settings()
