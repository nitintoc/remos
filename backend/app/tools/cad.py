"""The one built-in tool: simple CAD analyzer (section 9.2). A calculation, not AI.

The STEP file is untrusted, so it is read by cad_reader.py in its own process with a time
limit, a memory limit and a size limit on what it may write. Its output is thrown away (Open
CASCADE prints parts of the file it complains about); only the result file is read.
"""

import asyncio
import contextlib
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.errors import AppError
from app.tools.contract import ToolDefinition
from app.tools.runner import ToolFile, ToolRun

READER = Path(__file__).resolve().parent / "cad_reader.py"
BUILTIN_KEY = "cad_analyzer"
RESULT_LIMIT = 1024 * 1024  # bytes the reader may write


def _number(name: str, label: str, unit: str) -> dict[str, str]:
    return {"name": name, "label": label, "type": "number", "unit": unit}


CAD_ANALYZER = ToolDefinition.model_validate(
    {
        "name": "CAD analyzer",
        "description": "Measures a STEP file: size, volume, surface, plain cylindrical holes and "
        "bodies. No pockets, threads, tolerances or advice.",
        "inputs": [{"name": "part", "label": "STEP file", "type": "cad_file"}],
        "outputs": [
            {"name": "size_mm", "label": "Size", "type": "list", "items": "number", "unit": "mm"},
            _number("volume_cm3", "Volume", "cm³"),
            _number("surface_cm2", "Surface", "cm²"),
            {
                "name": "holes",
                "label": "Holes",
                "type": "table",
                "columns": [
                    _number("diameter_mm", "Diameter", "mm"),
                    _number("depth_mm", "Depth", "mm"),
                    _number("count", "Count", "pcs"),
                    {"name": "through", "label": "Through", "type": "yes_no"},
                ],
            },
            _number("body_count", "Bodies", "pcs"),
        ],
    }
)


def _limits(memory_mb: int, cpu_seconds: int) -> Callable[[], None] | None:
    def apply() -> None:  # runs in the child before the reader starts (Linux only)
        import resource

        memory = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        resource.setrlimit(resource.RLIMIT_FSIZE, (RESULT_LIMIT, RESULT_LIMIT))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    return apply if sys.platform == "linux" else None


async def analyze(
    path: Path, timeout_seconds: float | None = None, memory_mb: int | None = None
) -> ToolRun:
    settings = get_settings()
    timeout = timeout_seconds if timeout_seconds is not None else settings.cad_timeout_seconds
    memory = memory_mb if memory_mb is not None else settings.cad_memory_mb
    with tempfile.TemporaryDirectory(prefix="rf-cad-") as work:
        result_file = Path(work) / "result.json"
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(READER),
            str(path.resolve()),
            str(result_file),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=work,
            env={"PATH": "/usr/bin:/bin"},  # nothing from the app's environment
            preexec_fn=_limits(memory, int(timeout) + 1),
        )
        try:
            await asyncio.wait_for(process.wait(), timeout)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
            raise AppError("cad_timeout", status=422) from None
        except asyncio.CancelledError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            raise
        try:
            data = json.loads(result_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise AppError("cad_failed", status=422) from None  # killed, or out of memory
    if not data.get("ok"):
        code = data.get("error")
        raise AppError(
            code if code in ("cad_unreadable", "cad_no_solid") else "cad_failed", status=422
        )
    return ToolRun(outputs=data["outputs"], warnings=[str(w) for w in data.get("warnings", [])])


async def run_builtin(inputs: dict[str, Any]) -> ToolRun:
    """The built-in tool: one STEP file in, measurements out."""
    part = inputs["part"]
    if not isinstance(part, ToolFile):
        raise AppError("tool_failed", status=502)
    if part.mime != "model/step":
        raise AppError("not_a_step_file", status=422)
    return await analyze(part.path)
