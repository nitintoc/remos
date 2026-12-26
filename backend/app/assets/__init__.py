"""Assets module. See SPEC.md section 4.2. Other modules use only what is exported here."""

from app.assets.files import Download, document_revision_for_file, open_file
from app.assets.reader import ReaderClient, ReadResult, TextBlock
from app.assets.reading import list_reads, read_text
from app.assets.reading import loop as reading_loop
from app.assets.service import (
    add_asset,
    count_assets,
    create_asset,
    describe,
    history,
    list_assets,
    machines_by_name,
    revise,
    search_revisions,
    superseded,
)

__all__ = [
    "ReadResult",
    "ReaderClient",
    "TextBlock",
    "list_reads",
    "read_text",
    "reading_loop",
    "Download",
    "document_revision_for_file",
    "open_file",
    "add_asset",
    "count_assets",
    "create_asset",
    "describe",
    "history",
    "list_assets",
    "machines_by_name",
    "revise",
    "search_revisions",
    "superseded",
]
