"""Data labels and where content may go (section 8.2, rules 8 and 9). No database needed.

Rule 8: drawings stay inside when the owner says so; enforced on every call, fails closed.
Rule 9: wages never reach an agent, not even in error messages.
"""

import base64

import pytest
from pydantic import BaseModel, ValidationError

from app.ai import AiError, AiRequest, AiSettings, ContentPart, Label, enforce, strictest_label
from tests.ai_fakes import FakeProvider

ORG = "00000000-0000-0000-0000-000000000001"
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
INSIDE = AiSettings(
    providers=("local", "outside"), default_provider="local", keep_files_inside=True
)
OPEN = AiSettings(providers=("local", "outside"), default_provider="local", keep_files_inside=False)


class Answer(BaseModel):
    answer: str


def text(value: str, label: str) -> ContentPart:
    return ContentPart(kind="text", text=value, label=Label(label))


def request(*parts: ContentPart) -> AiRequest:
    return AiRequest(
        org_id=ORG,  # type: ignore[arg-type]
        purpose="test",
        system="Answer briefly.",
        parts=list(parts),
        output_schema=Answer,
        max_output_tokens=50,
    )


def outside() -> FakeProvider:
    return FakeProvider(name="outside", is_inside=False)


def test_wages_are_blocked_for_every_provider() -> None:
    req = request(text("Hourly wage 31.50", "wage"))
    for provider in (FakeProvider(), outside()):
        for settings in (INSIDE, OPEN):
            with pytest.raises(AiError) as err:
                enforce(req, provider, settings)
            assert err.value.code == "wage_blocked"


def test_a_drawing_may_not_go_outside_when_kept_inside() -> None:
    req = request(text("Part 4711", "customer"), text("Bore Ø12 H7", "drawing_or_cad"))
    with pytest.raises(AiError) as err:
        enforce(req, outside(), INSIDE)
    assert err.value.code == "drawing_must_stay_inside"


def test_an_image_counts_by_its_label() -> None:
    req = request(ContentPart(kind="image", image_base64=PNG, label=Label.DRAWING_OR_CAD))
    with pytest.raises(AiError):
        enforce(req, outside(), INSIDE)


def test_a_drawing_may_go_to_an_inside_provider() -> None:
    enforce(request(text("Bore Ø12 H7", "drawing_or_cad")), FakeProvider(), INSIDE)


def test_a_drawing_may_go_outside_when_the_owner_allows_it() -> None:
    enforce(request(text("Bore Ø12 H7", "drawing_or_cad")), outside(), OPEN)


def test_only_a_real_true_counts_as_inside() -> None:
    """Fails closed: a provider that does not say is_inside = True is treated as outside."""
    req = request(text("Bore Ø12 H7", "drawing_or_cad"))
    for odd in ("yes", 1, None):
        provider = FakeProvider(name="outside", is_inside=odd)  # type: ignore[arg-type]
        with pytest.raises(AiError):
            enforce(req, provider, INSIDE)


def test_shop_and_customer_content_may_go_outside() -> None:
    enforce(request(text("Hermle C42", "shop"), text("Huber GmbH", "customer")), outside(), INSIDE)


def test_unknown_labels_are_refused() -> None:
    with pytest.raises(ValidationError):
        ContentPart(kind="text", text="x", label="public")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ContentPart.model_validate({"kind": "text", "text": "x"})  # a label is required


def test_images_are_sent_as_data_never_as_links() -> None:
    for bad in ("http://127.0.0.1/drawing.png", "file:///etc/passwd", "not base64!", ""):
        with pytest.raises(ValidationError):
            ContentPart(kind="image", image_base64=bad, label=Label.DRAWING_OR_CAD)
    with pytest.raises(ValidationError):
        ContentPart(kind="image", text="drawing", label=Label.DRAWING_OR_CAD)
    with pytest.raises(ValidationError):
        ContentPart(kind="text", image_base64=PNG, label=Label.SHOP)


def test_purpose_is_a_short_code_not_content() -> None:
    with pytest.raises(ValidationError):
        AiRequest(
            org_id=ORG,  # type: ignore[arg-type]
            purpose="quote for Huber GmbH, part 4711",
            system="s",
            parts=[text("x", "shop")],
            output_schema=Answer,
            max_output_tokens=10,
        )


def test_results_keep_the_strictest_label() -> None:
    assert strictest_label([text("a", "shop")]) is Label.SHOP
    assert strictest_label([text("a", "shop"), text("b", "customer")]) is Label.CUSTOMER
    parts = [text("a", "customer"), text("b", "drawing_or_cad"), text("c", "shop")]
    assert strictest_label(parts) is Label.DRAWING_OR_CAD


def test_blocked_errors_carry_only_a_code() -> None:
    req = request(text("Hourly wage 31.50 for Ben", "wage"))
    with pytest.raises(AiError) as err:
        enforce(req, FakeProvider(), INSIDE)
    assert str(err.value) == "wage_blocked"
    assert "31.50" not in repr(err.value) and "Ben" not in repr(err.value)
