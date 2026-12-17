"""Static checks for query patterns that run fine but return wrong answers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .extract import Query


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str


AGG_OVER_JOIN = re.compile(r"\b(sum|count|avg|max|min)\s+by\s*\([^)]*\)\s*\(\s*[^()]*\bon\s*\(", re.I)
COUNTER_NO_RATE = re.compile(r"\b\w+_total\b(?![^\[]*\])")
RATE_FUNC = re.compile(r"\b(rate|irate|increase|resets)\s*\(")
UPPER_METRIC = re.compile(r"\b[a-z][a-z0-9]*_[A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*\b")
COUNT = re.compile(r"^\s*count\s*\(")


def lint(query: Query, lowercase_backend: bool = False) -> list[Finding]:
    expr = query.expr
    findings: list[Finding] = []

    if AGG_OVER_JOIN.search(expr):
        findings.append(Finding(
            "agg-over-join",
            "grouped aggregation wraps a vector match; aggregate each side to the same labels first",
        ))

    if COUNTER_NO_RATE.search(expr) and not RATE_FUNC.search(expr):
        findings.append(Finding("counter-without-rate", "a *_total counter is used without rate()/increase()"))

    if query.panel_type == "stat" and COUNT.match(expr) and "or vector(0)" not in expr:
        findings.append(Finding("count-no-zero", "count() returns no data instead of 0; add 'or vector(0)'"))

    if lowercase_backend:
        for name in UPPER_METRIC.findall(expr):
            findings.append(Finding("mixed-case-metric", f"backend lower-cases metric names: use {name.lower()}"))

    if query.panel_type in {"stat", "gauge", "table"} and not query.instant:
        findings.append(Finding("range-on-instant-panel", "single-value panel runs a range query; set instant"))

    return findings
