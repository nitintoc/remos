"""AI module (section 8). Other modules use only what is exported here."""

from app.ai.adapter import AiAdapter
from app.ai.configured import configured_adapter
from app.ai.local import LocalProvider
from app.ai.outside import PROVIDERS as OUTSIDE_PROVIDERS
from app.ai.policy import enforce, strictest_label
from app.ai.quick_test import QuickTestAnswer, quick_test_request
from app.ai.settings import (
    OUTSIDE,
    add_provider,
    load,
    provider_key,
    record_call,
    remove_provider,
    set_default_provider,
    set_intro_seen,
    set_keep_files_inside,
)
from app.ai.types import (
    AiError,
    AiProvider,
    AiRequest,
    AiResult,
    AiSettings,
    CallRecord,
    ContentPart,
    Label,
    ProviderRefused,
    ProviderReply,
    ProviderUnavailable,
)
from app.ai.uses import USES, data_use

__all__ = [
    "OUTSIDE",
    "OUTSIDE_PROVIDERS",
    "USES",
    "ProviderRefused",
    "add_provider",
    "data_use",
    "provider_key",
    "remove_provider",
    "set_default_provider",
    "AiAdapter",
    "configured_adapter",
    "AiError",
    "AiProvider",
    "AiRequest",
    "AiResult",
    "AiSettings",
    "CallRecord",
    "ContentPart",
    "Label",
    "LocalProvider",
    "ProviderReply",
    "ProviderUnavailable",
    "QuickTestAnswer",
    "enforce",
    "load",
    "quick_test_request",
    "record_call",
    "set_intro_seen",
    "set_keep_files_inside",
    "strictest_label",
]
