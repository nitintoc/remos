"""record module. See SPEC.md section 4.2. Other modules use only what is exported here."""

from app.record.service import entry, link, out_of_date, out_of_date_list

__all__ = ["entry", "link", "out_of_date", "out_of_date_list"]
