"""No customer content in logs (SPEC.md section 13): search words travel in the query string,
so access log lines keep the path only."""

import logging

from app.core.logs import QUERYLESS, install_log_filters


def _access_record(path: str) -> logging.LogRecord:
    # The same message and arguments uvicorn's HTTP protocols log for every request.
    return logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", path, "1.1", 200), None,
    )  # fmt: skip


def test_query_strings_are_removed_from_access_lines() -> None:
    record = _access_record("/api/assets?q=GeheimKunde&kind=material")
    assert QUERYLESS.filter(record) is True  # the line is kept ...
    assert "GeheimKunde" not in record.getMessage()  # ... without the search words
    assert "/api/assets" in record.getMessage()


def test_the_filter_is_on_the_uvicorn_access_logger() -> None:
    install_log_filters()
    install_log_filters()  # twice is harmless
    filters = logging.getLogger("uvicorn.access").filters
    assert filters.count(QUERYLESS) == 1


def test_a_logged_request_line_has_no_search_words(caplog) -> None:  # type: ignore[no-untyped-def]
    install_log_filters()
    access = logging.getLogger("uvicorn.access")
    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        access.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:5000",
            "GET",
            "/api/record/entries?q=GeheimKunde",
            "1.1",
            200,
        )
    assert "/api/record/entries" in caplog.text
    assert "GeheimKunde" not in caplog.text


def test_creating_the_app_installs_the_filter() -> None:
    from app.api.main import create_app

    access = logging.getLogger("uvicorn.access")
    access.removeFilter(QUERYLESS)
    create_app()
    assert QUERYLESS in access.filters
