"""Assets module. See SPEC.md section 4.2. Other modules use only what is exported here."""

from app.assets.files import Download, derived_path, document_revision_for_file, open_file
from app.assets.kinds import FIELD_FORMATS
from app.assets.reader import ReaderClient, ReadResult, TextBlock
from app.assets.reading import list_reads, read_again, read_text
from app.assets.reading import loop as reading_loop
from app.assets.service import (
    add_asset,
    count_assets,
    create_asset,
    describe,
    field_value,
    history,
    list_assets,
    machines_by_name,
    request_fields,
    request_sender,
    revise,
    search_revisions,
    superseded,
)
from app.assets.suggesting import accept as accept_suggestion
from app.assets.suggesting import ignore as ignore_suggestion
from app.assets.suggesting import list_pending as list_suggestions

__all__ = [
    "FIELD_FORMATS",
    "ReadResult",
    "ReaderClient",
    "TextBlock",
    "list_reads",
    "read_again",
    "read_text",
    "reading_loop",
    "accept_suggestion",
    "ignore_suggestion",
    "list_suggestions",
    "Download",
    "derived_path",
    "document_revision_for_file",
    "open_file",
    "add_asset",
    "count_assets",
    "create_asset",
    "describe",
    "field_value",
    "history",
    "list_assets",
    "machines_by_name",
    "request_fields",
    "request_sender",
    "revise",
    "search_revisions",
    "superseded",
]
