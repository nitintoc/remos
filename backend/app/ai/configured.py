"""The AI adapter as the settings describe it, for the API and the worker alike."""

from app.ai.adapter import AiAdapter
from app.ai.local import LocalProvider
from app.ai.outside import PROVIDERS as OUTSIDE_PROVIDERS
from app.ai.settings import provider_key
from app.core.config import get_settings


def configured_adapter() -> AiAdapter:
    """The bundled AI and every outside provider. Each shop uses an outside one only after its
    owner has added it with a key (decision 0001); the adapter refuses the others."""
    cfg = get_settings()
    local = LocalProvider(
        cfg.local_ai_url, cfg.local_ai_model, timeout_seconds=cfg.local_ai_timeout_seconds
    )
    outside = [
        cls(getattr(cfg, f"{name}_model"), provider_key, cfg.outside_ai_timeout_seconds)
        for name, cls in OUTSIDE_PROVIDERS.items()
    ]
    return AiAdapter([local, *outside])
