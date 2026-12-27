"""workflows module. See SPEC.md section 4.2 and 6. Other modules use only what is exported
here."""

from app.workflows.engine import queue_work

__all__ = ["queue_work"]
