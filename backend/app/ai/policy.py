"""Where content may go (section 8.2). Checked by the adapter on every call; fails closed."""

from collections.abc import Iterable

from app.ai.types import STRICTNESS, AiError, AiProvider, AiRequest, AiSettings, ContentPart, Label


def strictest_label(parts: Iterable[ContentPart]) -> Label:
    return max((p.label for p in parts), key=STRICTNESS.index)


def enforce(request: AiRequest, provider: AiProvider, settings: AiSettings) -> None:
    labels = {p.label for p in request.parts}
    if Label.WAGE in labels:  # rule 9: for every provider, whatever the settings
        raise AiError("wage_blocked")
    inside = getattr(provider, "is_inside", False) is True  # anything but True counts as outside
    if Label.DRAWING_OR_CAD in labels and settings.keep_files_inside is not False and not inside:
        raise AiError("drawing_must_stay_inside")  # rule 8
