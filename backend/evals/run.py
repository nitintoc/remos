"""Runs the example cases against one model and writes one line per case (decision 0019).

    python -m evals.run --provider local --label "Qwen3.5-4B" --size-mb 3412 --out results.jsonl

Each case goes through the app's own AI adapter, with its schema, checks and one retry. A line
holds the case, the rules passed, time and token counts: never the request or the answer, so a
results file can be kept and shared. With --answers, the answers of these made-up cases are
also written to a second file, to see why a rule failed; it is meant for the person running the
comparison and is not kept in the project.

Outside providers use the key that a shop added on the AI page (--org), read from the secret
store as the app does. The key never appears in arguments, output or files.
Drafted scripts run only in the sandbox (rule 11).
"""

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO
from uuid import UUID, uuid4

from app import ai, tools
from app.ai.local import LocalProvider
from app.ai.outside import PROVIDERS
from app.core.config import get_settings
from app.core.errors import AppError
from evals.cases import CASES, Case, Scripts


class SandboxScripts:
    def __init__(self, client: tools.SandboxClient) -> None:
        self._client = client

    async def run(self, code: str, inputs: dict[str, Any]) -> dict[str, Any]:
        try:
            return (await self._client.run(code, inputs)).outputs
        except AppError:
            return {}  # the script failed in the sandbox: its rules fail


def _no_record(_org: UUID, _call: Any) -> None:
    """Comparison runs are not shop work: nothing goes to ai_calls."""


async def run_case(
    adapter: ai.AiAdapter, settings: ai.AiSettings, case: Case, scripts: Scripts, org: UUID
) -> tuple[dict[str, Any], Any]:
    started = time.monotonic()
    line: dict[str, Any] = {"case": case.id, "use": case.use, "language": case.language}
    answer: Any = None
    try:
        result = await adapter.run(case.build(org), settings)
    except ai.AiError as err:
        line.update(shape=False, error=err.code, rules={}, must=sorted(case.must))
    else:
        rules = await case.check(result.output, scripts)
        answer = result.output.model_dump(mode="json")
        line.update(
            shape=True,
            rules=rules,
            must=sorted(case.must),
            retried=result.retried,
            prompt_tokens=result.prompt_tokens,
            output_tokens=result.output_tokens,
        )
    line["seconds"] = round(time.monotonic() - started, 1)
    return line, answer


async def run_all(
    adapter: ai.AiAdapter,
    settings: ai.AiSettings,
    cases: Sequence[Case],
    scripts: Scripts,
    meta: dict[str, Any],
    out: TextIO,
    answers: TextIO | None = None,
    org: UUID | None = None,
) -> list[dict[str, Any]]:
    org = org or uuid4()
    lines: list[dict[str, Any]] = []
    for case in cases:
        line, answer = await run_case(adapter, settings, case, scripts, org)
        line = {**meta, **line}
        lines.append(line)
        out.write(json.dumps(line, ensure_ascii=False) + "\n")
        out.flush()
        if answers is not None:
            answers.write(json.dumps({"case": case.id, "answer": answer}, ensure_ascii=False))
            answers.write("\n")
        passed = sum(line["rules"].values())
        print(
            f"{line['label']:<16} {case.id:<22} {line['seconds']:>6} s  "
            f"{passed}/{len(line['rules'])}" + ("" if line["shape"] else f"  {line['error']}"),
            file=sys.stderr,
            flush=True,
        )
    return lines


def _provider(name: str, label: str) -> ai.AiProvider:
    cfg = get_settings()
    if name == "local":
        return LocalProvider(cfg.local_ai_url, label, cfg.local_ai_timeout_seconds)
    cls = PROVIDERS[name]
    return cls(getattr(cfg, f"{name}_model"), ai.provider_key, cfg.outside_ai_timeout_seconds)


async def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Runs the example cases against one model.")
    parser.add_argument("--provider", choices=["local", *PROVIDERS], required=True)
    parser.add_argument("--label", required=True, help="the model's name in the table")
    parser.add_argument("--size-mb", type=int, default=0, help="model file size, local only")
    parser.add_argument("--org", type=UUID, help="the shop whose key is used (outside only)")
    parser.add_argument("--only", default="", help="run cases whose id starts with this")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args(argv)
    if args.provider != "local" and args.org is None:
        parser.error("an outside provider needs --org: the shop that added the key")

    cfg = get_settings()
    if not (cfg.sandbox_url and cfg.sandbox_secret.get_secret_value()):
        parser.error("the sandbox is needed for the drafted tools (REM_SANDBOX_URL)")
    scripts = SandboxScripts(
        tools.SandboxClient(cfg.sandbox_url, cfg.sandbox_secret, cfg.sandbox_timeout_seconds)
    )
    provider = _provider(args.provider, args.label)
    adapter = ai.AiAdapter([provider], recorder=_no_record)
    # The cases are made up, so they may go outside; wages are still blocked by the adapter.
    settings = ai.AiSettings(
        providers=(args.provider,), default_provider=args.provider, keep_files_inside=False
    )
    meta: dict[str, Any] = {"label": args.label, "provider": args.provider, "model": provider.model}
    if args.size_mb:
        meta["size_mb"] = args.size_mb
    cases = [c for c in CASES if c.id.startswith(args.only)]
    with args.out.open("a", encoding="utf-8") as out:
        answers = args.answers.open("a", encoding="utf-8") if args.answers else None
        try:
            await run_all(adapter, settings, cases, scripts, meta, out, answers, args.org)
        finally:
            if answers is not None:
                answers.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
