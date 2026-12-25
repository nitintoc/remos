"""AI module (section 8). Other modules use only what is exported here."""

from app.ai.adapter import AiAdapter
from app.ai.local import LocalProvider
from app.ai.policy import enforce, strictest_label
from app.ai.quick_test import QuickTestAnswer, quick_test_request
from app.ai.settings import load, record_call, set_intro_seen, set_keep_files_inside
from app.ai.types import (
    AiError,
    AiProvider,
    AiRequest,
    AiResult,
    AiSettings,
    CallRecord,
    ContentPart,
    Label,
    ProviderReply,
    ProviderUnavailable,
)

__all__ = [
    "AiAdapter",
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
