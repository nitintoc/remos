"""The quick test question on the AI page and the first-start page (section 11.4)."""

from uuid import UUID

from pydantic import BaseModel, Field

from app.ai.types import AiRequest, ContentPart, Label


class QuickTestAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=300)


def quick_test_request(org_id: UUID) -> AiRequest:
    question = "In one short sentence: what does a CNC milling machine do?"
    return AiRequest(
        org_id=org_id,
        purpose="ai_test",
        system="You help a machine shop. Answer in plain words.",
        parts=[ContentPart(kind="text", text=question, label=Label.SHOP)],
        output_schema=QuickTestAnswer,
        max_output_tokens=120,
    )
