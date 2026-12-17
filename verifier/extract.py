"""Pull PromQL queries out of Grafana dashboard JSON."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

BUILTINS = {
    "$__rate_interval": "5m",
    "$__interval": "1m",
    "$__range": "1h",
    "${__rate_interval}": "5m",
    "${__interval}": "1m",
    "${__range}": "1h",
}
VARIABLE = re.compile(r"\$\{(\w+)(?::\w+)?\}|\$(\w+)|\[\[(\w+)\]\]")


@dataclass(frozen=True)
class Query:
    dashboard: str
    panel: str
    ref_id: str
    expr: str
    instant: bool
    panel_type: str

    @property
    def location(self) -> str:
        return f"{self.dashboard} / {self.panel} / {self.ref_id}"


def substitute(expr: str, values: dict[str, str] | None = None) -> str:
    """Replace Grafana variables so the query can run outside Grafana.

    Built-in intervals get fixed durations. User variables become the value
    given, or '.*' so that `label=~"$var"` matches everything.
    """
    values = values or {}
    for token, replacement in BUILTINS.items():
        expr = expr.replace(token, replacement)

    def replace(match: re.Match) -> str:
        name = match.group(1) or match.group(2) or match.group(3)
        return values.get(name, ".*")

    return VARIABLE.sub(replace, expr)


def _panels(panels: list[dict]) -> Iterator[dict]:
    for panel in panels:
        if panel.get("type") == "row":
            yield from _panels(panel.get("panels", []))
        else:
            yield panel


def from_dashboard(data: dict, values: dict[str, str] | None = None) -> list[Query]:
    if "dashboard" in data and "panels" not in data:
        data = data["dashboard"]  # API export wrapper
    name = data.get("uid") or data.get("title", "untitled")
    queries = []
    for panel in _panels(data.get("panels", [])):
        for target in panel.get("targets", []):
            expr = (target.get("expr") or "").strip()
            if not expr or target.get("hide"):
                continue
            queries.append(Query(
                dashboard=name,
                panel=panel.get("title") or f"panel {panel.get('id')}",
                ref_id=target.get("refId", "A"),
                expr=substitute(expr, values),
                instant=bool(target.get("instant")),
                panel_type=panel.get("type", ""),
            ))
    return queries


def from_paths(paths: list[Path], values: dict[str, str] | None = None) -> list[Query]:
    files: list[Path] = []
    for path in paths:
        files.extend(sorted(path.rglob("*.json")) if path.is_dir() else [path])
    queries: list[Query] = []
    for file in files:
        queries.extend(from_dashboard(json.loads(file.read_text(encoding="utf-8")), values))
    return queries
