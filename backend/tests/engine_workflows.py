"""A workflow for the engine's crash test only (tests/test_engine.py). Each step writes a line
to a file, so the test can see which steps ran and how often. Not registered by the real worker."""

import time
from pathlib import Path

from dbos import DBOS


@DBOS.step()
def mark(path: str, label: str) -> None:
    _line(path, label)


@DBOS.step()
def slow(path: str) -> None:
    """Runs until the test creates the go-file: long enough for the test to kill the worker."""
    _line(path, "3-start")
    deadline = time.monotonic() + 120
    while not Path(path + ".go").exists() and time.monotonic() < deadline:
        time.sleep(0.2)
    _line(path, "3-done")


def _line(path: str, label: str) -> None:
    with Path(path).open("a", encoding="utf-8") as f:
        f.write(label + "\n")


@DBOS.workflow()
def three_steps(path: str) -> str:
    mark(path, "1")
    mark(path, "2")
    slow(path)
    return "done"
