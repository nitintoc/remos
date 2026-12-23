"""Assets module. See SPEC.md section 4.2. Other modules use only what is exported here."""

from app.assets.service import count_assets, create_asset

__all__ = ["count_assets", "create_asset"]
