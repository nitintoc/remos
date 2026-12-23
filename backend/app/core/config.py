"""Settings, read from environment variables with the prefix REM_."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REM_", extra="ignore")

    product_name: str = "Rem Foundry"  # assumption 9: one config value
    app_database_url: str = ""  # connects as rem_app
    migrator_database_url: str = ""  # connects as rem_migrator, migrations only
    public_origin: str = "http://localhost:3000"  # the local proxy address the browser uses
    session_days: int = 7
    cookie_name: str = "rf_session"
    login_max_failures: int = 10
    login_window_minutes: int = 15


@lru_cache
def get_settings() -> Settings:
    return Settings()
