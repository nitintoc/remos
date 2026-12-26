"""Runs one user script inside the box (SPEC 9.4, 9.5).

Reads {"code": ..., "inputs": {...}} as JSON from stdin, defines the script, calls its function
`run` with the inputs as named arguments and writes one JSON line to stdout:
{"ok": true, "outputs": {...}} or {"ok": false, "error": "<code>", "type": "<exception name>"}.
Anything the script prints goes to stderr, which the runner discards. Messages of exceptions are
not passed on: they may quote input values.
"""

import json
import os
import sys
from collections.abc import Iterable
from decimal import Decimal
from typing import Any, cast


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (set, tuple)):
        return list(cast("Iterable[Any]", value))
    raise TypeError(type(value).__name__)


def _answer(out: int, result: dict[str, Any]) -> None:
    try:
        line = json.dumps(result, default=_plain, allow_nan=False)
    except (TypeError, ValueError):
        line = json.dumps({"ok": False, "error": "script_output_invalid"})
    data = memoryview((line + "\n").encode())
    while data:  # a pipe may take less than everything at once
        data = data[os.write(out, data) :]


def main() -> None:
    out = os.dup(1)
    os.dup2(2, 1)  # print() in the script goes to stderr, not into the answer
    try:
        request = json.loads(sys.stdin.read())
        code, inputs = request["code"], request["inputs"]
    except (ValueError, KeyError, TypeError):
        _answer(out, {"ok": False, "error": "bad_request"})
        return
    namespace: dict[str, Any] = {"__name__": "tool"}
    try:
        exec(compile(code, "tool.py", "exec"), namespace)  # noqa: S102 - the box exists for this
    except BaseException as exc:  # noqa: BLE001 - any failure of the script is reported by type
        _answer(out, {"ok": False, "error": "script_error", "type": type(exc).__name__})
        return
    run = namespace.get("run")
    if not callable(run):
        _answer(out, {"ok": False, "error": "no_run_function"})
        return
    try:
        result = run(**inputs)
    except MemoryError:
        _answer(out, {"ok": False, "error": "memory_limit"})
        return
    except BaseException as exc:  # noqa: BLE001
        _answer(out, {"ok": False, "error": "script_error", "type": type(exc).__name__})
        return
    if not isinstance(result, dict) or not all(isinstance(k, str) for k in result):  # pyright: ignore[reportUnknownVariableType]
        _answer(out, {"ok": False, "error": "script_output_invalid"})
        return
    _answer(out, {"ok": True, "outputs": result})


if __name__ == "__main__":
    main()
