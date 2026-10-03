# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
"""Codex report parsing and short-lived app-server exchange."""

import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("codex_usage", ROOT / "codex-usage/codex_usage.py")
codex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(codex)


class ParseTests(unittest.TestCase):
    def test_multi_bucket_matches_window_duration(self):
        result = {"rateLimitsByLimitId": {"other": {"primary": {"usedPercent": 9,
                  "windowDurationMins": 300}}, "codex": {"primary": {"usedPercent": 44,
                  "windowDurationMins": 10080, "resetsAt": 2000}, "secondary": {
                  "usedPercent": 22, "windowDurationMins": 300, "resetsAt": 1500}}}}
        report = codex.parse_limits(result, 1000)
        self.assertEqual(report["limits"]["five_hour"]["used_percentage"], 22)
        self.assertEqual(report["limits"]["seven_day"]["used_percentage"], 44)
        self.assertEqual(report["limits"]["five_hour"]["as_of"], 1000)

    def test_fallback_missing_and_expired(self):
        report = codex.parse_limits({"rateLimits": {"primary": {"usedPercent": 5,
                                   "windowDurationMins": 300, "resetsAt": 900}}}, 1000)
        self.assertTrue(report["limits"]["five_hour"]["expired"])
        self.assertIsNone(report["limits"]["seven_day"])

    def test_no_bucket_requires_sign_in(self):
        self.assertEqual(codex.parse_limits({"rateLimits": None}, 1000)["status"], "sign_in_required")

    def test_other_bucket_is_not_codex(self):
        report = codex.parse_limits({"rateLimits": {"limitId": "other", "primary": {
            "usedPercent": 99, "windowDurationMins": 300}}}, 1000)
        self.assertIsNone(report["limits"]["five_hour"])


class ProtocolTests(unittest.TestCase):
    def fake_server(self, body, timeout=1):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fake-codex"
            path.write_text(body, encoding="utf-8")
            return codex.read_limits([sys.executable, str(path)], timeout=timeout)

    def test_handshake_then_read(self):
        report = self.fake_server('''import json, sys
first = json.loads(sys.stdin.readline())
print(json.dumps({"id": first["id"], "result": {}}), flush=True)
ack = json.loads(sys.stdin.readline())
request = json.loads(sys.stdin.readline())
assert ack["method"] == "initialized" and request["method"] == "account/rateLimits/read"
print(json.dumps({"id": request["id"], "result": {"rateLimits": {"primary": {
    "usedPercent": 31, "windowDurationMins": 300, "resetsAt": 9999999999}}}}), flush=True)
''')
        self.assertTrue(report["available"])
        self.assertEqual(report["limits"]["five_hour"]["used_percentage"], 31)

    def test_login_failure_is_sanitized(self):
        report = self.fake_server('''import json, sys
print('{"id":1,"result":{}}', flush=True)
sys.stdin.readline(); sys.stdin.readline(); sys.stdin.readline()
print('{"id":2,"error":{"message":"secret credential text"}}', flush=True)
''')
        self.assertEqual(report["status"], "sign_in_required")
        self.assertNotIn("secret", str(report))

    def test_an_older_cli_without_the_method(self):
        report = self.fake_server('''import json, sys
print('{"id":1,"result":{}}', flush=True)
sys.stdin.readline(); sys.stdin.readline(); sys.stdin.readline()
print(json.dumps({"id": 2, "error": {"code": -32600, "message": "Invalid request: unknown variant"}}), flush=True)
''')
        self.assertEqual(report["status"], "error")
        self.assertIn("update it", report["error"])
        self.assertNotIn("variant", str(report))

    def test_a_server_gone_before_the_first_write(self):
        # The pipe breaks on the first write, and again when closing tries to flush what's left.
        class BrokenPipe(io.StringIO):
            def flush(self):
                raise BrokenPipeError
            close = flush

        class Gone:
            def __init__(self, *args, **kwargs):
                self.stdin, self.stdout = BrokenPipe(), io.StringIO()
            kill = wait = lambda self: None

        with mock.patch.object(codex.subprocess, "Popen", Gone):
            report = codex.read_limits("codex")
        self.assertEqual((report["status"], report["error"]), ("error", "Codex app-server failed"))

    def test_malformed_json_and_timeout(self):
        malformed = self.fake_server('print("broken", flush=True)\n')
        self.assertIn("malformed", malformed["error"])
        timed = self.fake_server('import time\ntime.sleep(2)\n', timeout=0.1)
        self.assertIn("timed out", timed["error"])

    def test_missing_command(self):
        self.assertEqual(codex.read_limits("/nonexistent/codex")["status"], "missing")


if __name__ == "__main__":
    unittest.main()
