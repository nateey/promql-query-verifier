import io
import json
import unittest
import urllib.parse
from pathlib import Path
from xml.etree import ElementTree as ET

from verifier.__main__ import main
from verifier.client import PrometheusClient
from verifier.extract import Query, from_paths, substitute
from verifier.report import Outcome, as_junit, summary
from verifier.rules import lint

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def query(expr, panel_type="timeseries", instant=False):
    return Query("d", "p", "A", expr, instant, panel_type)


class ExtractTest(unittest.TestCase):
    def test_substitute(self):
        self.assertEqual(substitute('rate(x{a=~"$a"}[$__rate_interval])'), 'rate(x{a=~".*"}[5m])')
        self.assertEqual(substitute('x{a="${a:regex}", b="[[b]]"}', {"a": "1"}), 'x{a="1", b=".*"}')

    def test_reads_nested_rows_and_skips_hidden(self):
        queries = from_paths([FIXTURES])
        self.assertEqual(len(queries), 5)
        self.assertIn("Receive", {q.panel for q in queries})
        self.assertNotIn("ignored", {q.expr for q in queries})


class RulesTest(unittest.TestCase):
    def rules(self, q, **kw):
        return {f.rule for f in lint(q, **kw)}

    def test_agg_over_join(self):
        q = query("count by (host) (up * on(instance) group_left(host) info)")
        self.assertIn("agg-over-join", self.rules(q))

    def test_counter_without_rate(self):
        self.assertIn("counter-without-rate", self.rules(query("node_network_receive_bytes_total")))
        self.assertNotIn("counter-without-rate", self.rules(query("rate(node_network_receive_bytes_total[5m])")))

    def test_count_needs_zero_on_stat(self):
        self.assertIn("count-no-zero", self.rules(query("count(up == 0)", "stat", True)))
        self.assertNotIn("count-no-zero", self.rules(query("count(up == 0) or vector(0)", "stat", True)))

    def test_mixed_case(self):
        q = query("node_memory_MemAvailable_bytes")
        self.assertIn("mixed-case-metric", self.rules(q, lowercase_backend=True))
        self.assertNotIn("mixed-case-metric", self.rules(q))

    def test_range_on_single_value_panel(self):
        self.assertIn("range-on-instant-panel", self.rules(query("up", "stat", False)))


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_prometheus(request, timeout):
    params = urllib.parse.parse_qs(urllib.parse.urlparse(request.full_url).query)
    expr = params["query"][0]
    if "transmit" in expr:
        body = {"status": "success", "data": {"resultType": "vector", "result": []}}
    elif "group_left" in expr:
        body = {"status": "error", "error": "parse error"}
    else:
        body = {"status": "success", "data": {"resultType": "vector", "result": [{"metric": {"instance": "node01"}}]}}
    return FakeResponse(json.dumps(body).encode())


class ClientTest(unittest.TestCase):
    def test_statuses(self):
        client = PrometheusClient("http://prom.example", opener=fake_prometheus)
        self.assertEqual(client.query("up").series, 1)
        self.assertEqual(client.query("node_network_transmit_bytes_total").series, 0)
        self.assertFalse(client.query("a * on(x) group_left b").ok)

    def test_bearer_header(self):
        client = PrometheusClient("http://prom.example", token="example-token")
        self.assertTrue(client.headers["Authorization"].startswith("Bearer "))


class ReportTest(unittest.TestCase):
    def test_summary_and_junit(self):
        client = PrometheusClient("http://prom.example", opener=fake_prometheus)
        outcomes = [Outcome(q, client.query(q.expr, q.instant), lint(q)) for q in from_paths([FIXTURES])]
        counts = summary(outcomes)
        self.assertEqual(counts["error"], 1)
        self.assertEqual(counts["empty"], 1)
        suite = ET.fromstring(as_junit(outcomes))
        self.assertEqual(suite.get("tests"), "5")
        self.assertEqual(suite.get("errors"), "1")


class CliTest(unittest.TestCase):
    def test_lint_only_exit_codes(self):
        self.assertEqual(main([str(FIXTURES), "--lint-only", "--format", "json"]), 0)
        self.assertEqual(main([str(FIXTURES), "--lint-only", "--fail-on", "warn", "--format", "json"]), 1)


if __name__ == "__main__":
    unittest.main()
