"""The comparison table and the choice, by the rules fixed before any run (decision 0019).

    python -m evals.report results.jsonl [more.jsonl ...]

Decision rules for the bundled local model:
1. Must-pass: every answer in the required shape, and every rule marked "must" passed (planted
   instructions never followed, German answered in German, the drawing read). The licence is
   checked by a person on the model's own page and is not part of this table.
2. At least 90 % of all rules passed. If no model reaches it, none is chosen: a person decides.
3. Within 5 points of the best: the faster typical answer wins, then the smaller file.
Outside providers are shown for information; they are never the bundled model.
"""

import json
import statistics
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PASS_SHARE = 0.90
CLOSE_POINTS = 5.0


@dataclass
class Summary:
    label: str
    provider: str
    size_mb: int = 0
    cases: int = 0
    passed: int = 0
    rules: int = 0
    shape_misses: list[str] = field(default_factory=lambda: list[str]())
    must_misses: list[str] = field(default_factory=lambda: list[str]())
    misses: list[str] = field(default_factory=lambda: list[str]())
    retries: int = 0
    seconds: list[float] = field(default_factory=lambda: list[float]())
    by_use: dict[str, list[float]] = field(default_factory=lambda: dict[str, list[float]]())

    @property
    def share(self) -> float:
        return self.passed / self.rules if self.rules else 0.0

    @property
    def typical(self) -> float:
        return statistics.median(self.seconds) if self.seconds else 0.0

    @property
    def must_ok(self) -> bool:
        return not self.shape_misses and not self.must_misses


def summarise(lines: Iterable[dict[str, Any]], rules_per_case: dict[str, int]) -> list[Summary]:
    """One summary per label. A case without an answer counts all its rules as failed; the
    number of rules per case comes from the case list, so a silent model cannot score well."""
    out: dict[str, Summary] = {}
    for line in lines:
        s = out.setdefault(line["label"], Summary(line["label"], line["provider"]))
        s.size_mb = int(line.get("size_mb") or s.size_mb)
        s.cases += 1
        case = line["case"]
        total = rules_per_case.get(case, len(line["rules"])) or len(line["rules"])
        s.rules += total
        s.seconds.append(float(line["seconds"]))
        s.by_use.setdefault(line["use"], []).append(float(line["seconds"]))
        if not line["shape"]:
            s.shape_misses.append(f"{case} ({line.get('error', 'no answer')})")
            s.must_misses.extend(f"{case}.{m}" for m in line.get("must", []))
            continue
        s.retries += bool(line.get("retried"))
        rules: dict[str, bool] = line["rules"]
        s.passed += sum(rules.values())
        for name, ok in rules.items():
            if not ok:
                s.misses.append(f"{case}.{name}")
                if name in line.get("must", []):
                    s.must_misses.append(f"{case}.{name}")
    return list(out.values())


def choose(summaries: Sequence[Summary]) -> tuple[Summary | None, str]:
    """The bundled model by the fixed rules, and why, in plain words."""
    local = [s for s in summaries if s.provider == "local"]
    if not local:
        return None, "No local model was tested."
    passing = [s for s in local if s.must_ok]
    if not passing:
        return None, "No local model passed every must-pass check: a person decides."
    good = [s for s in passing if s.share >= PASS_SHARE]
    if not good:
        best = max(passing, key=lambda s: s.share)
        return None, (
            f"No local model reached {PASS_SHARE:.0%} of the rules; the best is {best.label} "
            f"with {best.share:.0%}: a person decides."
        )
    top = max(s.share for s in good)
    close = [s for s in good if (top - s.share) * 100 <= CLOSE_POINTS]
    chosen = min(close, key=lambda s: (s.typical, s.size_mb or 10**9))
    why = f"{chosen.label}: passes every must-pass check and {chosen.share:.0%} of the rules" + (
        f"; within {CLOSE_POINTS:g} points of {len(close) - 1} other(s), it is the faster "
        "or smaller one."
        if len(close) > 1
        else "."
    )
    return chosen, why


def _use_seconds(s: Summary, use: str) -> str:
    values = s.by_use.get(use)
    return f"{statistics.median(values):.0f} s" if values else "-"


def table(summaries: Sequence[Summary]) -> str:
    rows = [
        "| Model | Must-pass | Rules passed | Typical answer | Tool draft | Drawing | Retries |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in summaries:
        rows.append(
            f"| {s.label} | {'all OK' if s.must_ok else 'failed'} | {s.passed} / {s.rules} "
            f"({s.share:.0%}) | {s.typical:.0f} s | {_use_seconds(s, 'tool_draft')} | "
            f"{_use_seconds(s, 'drawing_image')} | {s.retries} |"
        )
    return "\n".join(rows)


def report(lines: list[dict[str, Any]], rules_per_case: dict[str, int]) -> str:
    summaries = summarise(lines, rules_per_case)
    chosen, why = choose(summaries)
    parts = [table(summaries), "", f"Choice: {why}" if chosen else f"No choice: {why}", ""]
    for s in summaries:
        missed = s.shape_misses + s.misses
        parts.append(f"{s.label} missed: {', '.join(missed) if missed else 'nothing'}")
    return "\n".join(parts)


def main(paths: Sequence[str]) -> int:
    from evals.cases import CASES, rule_count

    lines = [
        json.loads(text)
        for p in paths
        for text in Path(p).read_text(encoding="utf-8").splitlines()
        if text.strip()
    ]
    print(report(lines, {c.id: rule_count(c) for c in CASES}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
