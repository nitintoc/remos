"""Log hygiene (SPEC.md section 13): no customer content, secrets or wages in logs.

Request bodies are never logged. Paths hold only ids. Query strings can hold search words,
which may be customer content, so access log lines keep the path and drop the query.
"""

import logging


class DropQueryString(logging.Filter):
    """Removes everything after "?" from the path in uvicorn's access log lines."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


QUERYLESS = DropQueryString()


def install_log_filters() -> None:
    """Called when the app is created. Safe to call more than once."""
    access = logging.getLogger("uvicorn.access")
    if QUERYLESS not in access.filters:
        access.addFilter(QUERYLESS)
