"""Running a tool version. Built-in tools are product code; scripts run only in the sandbox."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from app.core.errors import AppError
from app.tools.contract import ToolDefinition, check_outputs

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolVersion:
    id: UUID
    lineage_id: UUID
    version: int
    origin: str
    definition: ToolDefinition
    code: str | None
    builtin_key: str | None
    created_at: datetime


@dataclass(frozen=True)
class ToolFile:
    """A stored file given to a tool: by its random storage path, never by its name."""

    file_id: str
    path: Path
    mime: str
    sha256: str


@dataclass(frozen=True)
class ToolRun:
    """What a tool returns (section 9.1). Outputs must match the definition."""

    outputs: dict[str, Any]
    warnings: list[str] = field(default_factory=lambda: [])
    confidence: float | None = None
    source_revisions: list[str] = field(default_factory=lambda: [])


Builtin = Callable[[dict[str, Any]], Awaitable[ToolRun]]


class ScriptRunner(Protocol):
    async def run(self, code: str, inputs: dict[str, Any]) -> ToolRun: ...


class ToolRunners:
    def __init__(
        self, builtins: Mapping[str, Builtin], scripts: ScriptRunner | None = None
    ) -> None:
        self.builtins = dict(builtins)
        self.scripts = scripts  # None until the sandbox service exists and proves gVisor works

    async def run(self, tool: ToolVersion, inputs: dict[str, Any]) -> ToolRun:
        if tool.origin == "builtin":
            fn = self.builtins.get(tool.builtin_key or "")
            if fn is None:
                raise AppError("tool_unavailable", status=503)
            result = await self._call(lambda: fn(inputs))
        else:
            if self.scripts is None:  # rule 11: no sandbox, no script
                raise AppError("sandbox_unavailable", status=503)
            scripts, code = self.scripts, tool.code or ""
            result = await self._call(lambda: scripts.run(code, inputs))
        if check_outputs(tool.definition, result.outputs):
            raise AppError("tool_output_invalid", status=502)
        return result

    async def _call(self, start: Callable[[], Awaitable[ToolRun]]) -> ToolRun:
        try:
            return await start()
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - messages may quote inputs: log the type only
            log.warning("Tool failed: %s", type(exc).__name__)
            raise AppError("tool_failed", status=502) from None
