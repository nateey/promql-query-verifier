"""Prometheus HTTP API client (works with Prometheus, Thanos, Mimir, OpenObserve)."""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field


@dataclass
class QueryResult:
    ok: bool
    series: int = 0
    error: str = ""
    seconds: float = 0.0
    sample: list[dict] = field(default_factory=list)


class PrometheusClient:
    def __init__(self, base_url: str, user: str = "", password: str = "", token: str = "",
                 timeout: float = 30.0, opener=urllib.request.urlopen):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._open = opener
        self.headers = {"Accept": "application/json"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        elif user:
            creds = base64.b64encode(f"{user}:{password}".encode()).decode()
            self.headers["Authorization"] = f"Basic {creds}"

    def _get(self, path: str, params: dict[str, str]) -> dict:
        url = f"{self.base_url}{path}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, headers=self.headers)
        try:
            with self._open(request, timeout=self.timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as err:
            try:
                return json.loads(err.read())
            except (json.JSONDecodeError, AttributeError, TypeError):
                return {"status": "error", "error": f"HTTP {err.code}"}

    def query(self, expr: str, instant: bool = True, lookback: int = 3600, step: int = 60) -> QueryResult:
        started = time.monotonic()
        now = int(time.time())
        try:
            if instant:
                payload = self._get("/api/v1/query", {"query": expr, "time": str(now)})
            else:
                payload = self._get("/api/v1/query_range", {
                    "query": expr, "start": str(now - lookback), "end": str(now), "step": str(step),
                })
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            return QueryResult(ok=False, error=str(err), seconds=time.monotonic() - started)

        elapsed = time.monotonic() - started
        if payload.get("status") != "success":
            return QueryResult(ok=False, error=payload.get("error", "unknown error"), seconds=elapsed)
        data = payload.get("data", {})
        result = data.get("result", [])
        if data.get("resultType") == "scalar":
            result = [{"metric": {}, "value": result}]
        return QueryResult(ok=True, series=len(result), seconds=elapsed,
                           sample=[r.get("metric", {}) for r in result[:3]])
