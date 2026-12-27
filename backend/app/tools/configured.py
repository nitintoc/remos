"""The tool runners as the settings describe them, for the API and the worker alike."""

from app.core.config import get_settings
from app.tools.cad import run_builtin as run_cad_analyzer
from app.tools.runner import ToolRunners
from app.tools.sandbox import SandboxClient


def configured_runners() -> ToolRunners:
    """Built-in tools run here. Script tools run only in the sandbox runner; without it they are
    refused with sandbox_unavailable (rule 11)."""
    cfg = get_settings()
    scripts = (
        SandboxClient(cfg.sandbox_url, cfg.sandbox_secret, cfg.sandbox_timeout_seconds)
        if cfg.sandbox_url and cfg.sandbox_secret.get_secret_value()
        else None
    )
    return ToolRunners(builtins={"cad_analyzer": run_cad_analyzer}, scripts=scripts)
