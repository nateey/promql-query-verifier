"""Text, JSON and JUnit reports."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from .client import QueryResult
from .extract import Query
from .rules import Finding


@dataclass
class Outcome:
    query: Query
    result: QueryResult | None
    findings: list[Finding] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.result is not None and not self.result.ok:
            return "error"
        if self.result is not None and self.result.series == 0:
            return "empty"
        if self.findings:
            return "warn"
        return "ok"


ORDER = ["error", "empty", "warn", "ok"]


def summary(outcomes: list[Outcome]) -> dict[str, int]:
    counts = {status: 0 for status in ORDER}
    for outcome in outcomes:
        counts[outcome.status] += 1
    return counts


def as_text(outcomes: list[Outcome], verbose: bool = False) -> str:
    lines = []
    for outcome in sorted(outcomes, key=lambda o: (ORDER.index(o.status), o.query.location)):
        if outcome.status == "ok" and not verbose:
            continue
        detail = ""
        if outcome.result and outcome.result.error:
            detail = outcome.result.error
        elif outcome.result:
            detail = f"{outcome.result.series} series in {outcome.result.seconds:.2f}s"
        lines.append(f"{outcome.status.upper():5} {outcome.query.location}  {detail}".rstrip())
        for finding in outcome.findings:
            lines.append(f"      [{finding.rule}] {finding.message}")
        if verbose or outcome.status in ("error", "empty"):
            lines.append(f"      {outcome.query.expr}")
    counts = summary(outcomes)
    lines.append(" ".join(f"{k}={v}" for k, v in counts.items()) + f" total={len(outcomes)}")
    return "\n".join(lines)


def as_json(outcomes: list[Outcome]) -> str:
    rows = []
    for o in outcomes:
        rows.append({
            "dashboard": o.query.dashboard,
            "panel": o.query.panel,
            "ref_id": o.query.ref_id,
            "expr": o.query.expr,
            "status": o.status,
            "series": o.result.series if o.result else None,
            "error": o.result.error if o.result else "",
            "findings": [f.__dict__ for f in o.findings],
        })
    return json.dumps({"summary": summary(outcomes), "queries": rows}, indent=2)


def as_junit(outcomes: list[Outcome]) -> str:
    counts = summary(outcomes)
    suite = ET.Element("testsuite", name="promql", tests=str(len(outcomes)),
                       failures=str(counts["empty"] + counts["warn"]), errors=str(counts["error"]))
    for o in outcomes:
        case = ET.SubElement(suite, "testcase", classname=o.query.dashboard, name=f"{o.query.panel} [{o.query.ref_id}]")
        if o.status == "error":
            ET.SubElement(case, "error", message=o.result.error if o.result else "").text = o.query.expr
        elif o.status in ("empty", "warn"):
            message = "; ".join(f.message for f in o.findings) or "query returned no series"
            ET.SubElement(case, "failure", message=message).text = o.query.expr
    return ET.tostring(suite, encoding="unicode")
