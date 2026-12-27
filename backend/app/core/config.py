"""Settings, read from environment variables with the prefix REM_."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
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
    # Files (section 10.1). Stored under random names inside this folder, never under file names.
    file_store_dir: str = ".data/files"
    secret_dir: str = ".data/secrets"  # noqa: S105 - a folder, not a secret (core/secrets.py)
    file_max_bytes: int = 100 * 1024 * 1024  # 100 MB (product owner default, M1)
    # Local AI (section 8.1, docs/decisions/0008). The package points this at its local-ai
    # service; for development, llama-server on this port. Empty means "not installed".
    local_ai_url: str = "http://127.0.0.1:8090"
    local_ai_model: str = "Qwen3.5-4B"  # display name of the bundled model file
    local_ai_runs_on: Literal["processor", "graphics"] = "processor"
    local_ai_timeout_seconds: float = 300
    # Outside AI providers (decision 0001). Model names live here, never in code paths; step 9
    # compares them. Each shop adds its own key on the AI page.
    anthropic_model: str = "claude-sonnet-5-6"
    openai_model: str = "gpt-6.2-sol"
    mistral_model: str = "mistral-large-4-0"
    outside_ai_timeout_seconds: float = 120
    # CAD analyzer (section 9.2): limits for the separate reader process.
    cad_timeout_seconds: float = 60
    cad_memory_mb: int = 2048
    # Sandbox runner for script tools (section 9.5). Empty means not installed: scripts do not
    # run (rule 11). The secret comes from the protected settings file only.
    sandbox_url: str = ""
    sandbox_secret: SecretStr = SecretStr("")
    sandbox_timeout_seconds: float = 10
    # Document reader (section 10.1). Empty means not installed: documents wait as "not read".
    reader_url: str = ""
    reader_secret: SecretStr = SecretStr("")
    # Test mailbox for M3 (decision 0021): emails go to Mailpit inside this computer, never out.
    # host:port of its SMTP side; empty means no mailbox, and approved emails fail plainly.
    test_mailbox_smtp: str = ""
    test_mailbox_from: str = "angebote@remfoundry.test"
    test_mailbox_timeout_seconds: float = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()
