"""context module (SPEC 8.4). Other modules use only what is exported here."""

from app.context.loading import DATA_RULE, SHOP_KINDS, Context, as_data, load

__all__ = ["DATA_RULE", "SHOP_KINDS", "Context", "as_data", "load"]
