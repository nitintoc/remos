"""Every use of AI in the app, and what it sends (SPEC 8.2: before an owner switches on an outside
provider, show which steps would send which data). A test checks that every purpose in the code
is listed here."""

from dataclasses import dataclass

from app.ai.types import AiSettings, Label


@dataclass(frozen=True)
class Use:
    title: str
    what: str
    label: Label
    # Background work that runs on this computer's AI while drawings stay inside (decision 0018)
    inside_when_kept: bool = False


USES: dict[str, Use] = {
    "ai_test": Use("The test question on this page", "A fixed question, no shop data", Label.SHOP),
    "tool_draft": Use("Writing a tool with AI", "The description you type", Label.SHOP),
    "agent_draft": Use(
        "Filling in an agent with AI",
        "The description you type and the names of your tools",
        Label.SHOP,
    ),
    "workflow_draft": Use(
        "Drafting a workflow with AI",
        "The description you type, and the names, jobs, inputs and outputs of your agents and "
        "tools",
        Label.SHOP,
    ),
    "agent_run": Use(
        "Agents",
        "The agent's job, the shop data you let it see and the values of its step. Text from "
        "documents only if drawings may leave this computer",
        Label.CUSTOMER,
    ),
    "document_type": Use(
        "Recognising document types",
        "Text read from your documents",
        Label.DRAWING_OR_CAD,
        inside_when_kept=True,
    ),
    "document_facts": Use(
        "Finding facts in documents",
        "Text read from your documents, and the names of your materials, tools and machines",
        Label.DRAWING_OR_CAD,
        inside_when_kept=True,
    ),
}


def outside_use(purpose: str, settings: AiSettings) -> str:
    """For one use with an outside provider: sent, stays_here, or never."""
    use = USES[purpose]
    if use.label == Label.WAGE:
        return "never"
    if use.label == Label.DRAWING_OR_CAD and settings.keep_files_inside:
        return "stays_here"
    return "sent"


def data_use(settings: AiSettings) -> list[dict[str, str]]:
    return [
        {"purpose": p, "title": u.title, "what": u.what, "outside": outside_use(p, settings)}
        for p, u in USES.items()
    ]
