"""Assets module. See SPEC.md section 4.2. Other modules use only what is exported here."""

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
