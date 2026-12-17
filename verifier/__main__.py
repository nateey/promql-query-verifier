"""python -m verifier dashboards/ --url http://localhost:9090"""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .client import PrometheusClient
from .extract import from_paths
from .report import Outcome, as_json, as_junit, as_text, summary
from .rules import lint


def parse_vars(pairs: list[str]) -> dict[str, str]:
    values = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        if not key or not _:
            raise SystemExit(f"--var expects name=value, got {pair!r}")
        values[key] = value
    return values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="verifier")
    parser.add_argument("paths", nargs="+", type=Path, help="dashboard JSON files or folders")
    parser.add_argument("--url", default=os.environ.get("PROM_URL", ""), help="Prometheus-compatible base URL")
    parser.add_argument("--var", action="append", default=[], help="template variable, name=value")
    parser.add_argument("--lint-only", action="store_true", help="skip live queries")
    parser.add_argument("--lowercase-backend", action="store_true", help="warn on mixed-case metric names")
    parser.add_argument("--format", choices=["text", "json", "junit"], default="text")
    parser.add_argument("--fail-on", choices=["error", "empty", "warn"], default="error")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    queries = from_paths(args.paths, parse_vars(args.var))
    if not queries:
        print("no queries found", file=sys.stderr)
        return 2

    client = None
    if not args.lint_only:
        if not args.url:
            print("set --url or PROM_URL (or use --lint-only)", file=sys.stderr)
            return 2
        client = PrometheusClient(
            args.url,
            user=os.environ.get("PROM_USER", ""),
            password=os.environ.get("PROM_PASSWORD", ""),
            token=os.environ.get("PROM_TOKEN", ""),
        )

    def check(query):
        result = client.query(query.expr, instant=query.instant) if client else None
        return Outcome(query, result, lint(query, args.lowercase_backend))

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        outcomes = list(pool.map(check, queries))

    render = {"text": lambda o: as_text(o, args.verbose), "json": as_json, "junit": as_junit}[args.format]
    print(render(outcomes))

    counts = summary(outcomes)
    failing = {"error": ["error"], "empty": ["error", "empty"], "warn": ["error", "empty", "warn"]}[args.fail_on]
    return 1 if any(counts[s] for s in failing) else 0


if __name__ == "__main__":
    raise SystemExit(main())
