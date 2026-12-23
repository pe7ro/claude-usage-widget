# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
"""Tests for claude-usage/claude_usage.py.

    python3 -m unittest discover -s tests

Every test runs against a temporary state dir and a temporary Claude config dir, so nothing
here touches the real ~/.local/state or ~/.claude, and none runs the real `claude` command.
"""

import copy
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True  # no __pycache__ beside the script in the repo

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "claude-usage" / "claude_usage.py"

spec = importlib.util.spec_from_file_location("claude_usage", SCRIPT)
cu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cu)

FULL = json.loads((HERE / "fixtures" / "full.json").read_text())
EARLY = json.loads((HERE / "fixtures" / "early.json").read_text())
GET_USAGE = json.loads((HERE / "fixtures" / "get_usage.json").read_text())
FIVE_RESET = FULL["rate_limits"]["five_hour"]["resets_at"]
NOW = FIVE_RESET - (2 * 3600 + 13 * 60)  # 2h 13m before the 5-hour window resets


def status(base=FULL, **changes):
    s = copy.deepcopy(base)
    for key, value in changes.items():
        s[key] = value
    return s


def with_limits(s, five=None, seven=None):
    s = copy.deepcopy(s)
    s["rate_limits"] = {}
    if five:
        s["rate_limits"]["five_hour"] = {"used_percentage": five[0], "resets_at": five[1]}
    if seven:
        s["rate_limits"]["seven_day"] = {"used_percentage": seven[0], "resets_at": seven[1]}
    return s


def run_main(argv, stdin_text, stdin_encoding="utf-8"):
    """Claude Code writes UTF-8; `stdin_encoding` is what Python's text layer assumes."""
    out, err = io.StringIO(), io.StringIO()
    stdin = io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8")), encoding=stdin_encoding)
    with mock.patch("sys.stdin", stdin), redirect_stdout(out), redirect_stderr(err):
        code = cu.main(argv)
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def assertMode(self, path, mode):
        if not cu.ON_WINDOWS:  # it has no such file modes
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {
            "CLAUDE_USAGE_STATE_DIR": str(root / "state"),
            "CLAUDE_CONFIG_DIR": str(root / "claude"),
            "CLAUDE_USAGE_CLAUDE": str(root / "no-claude"),
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class Writing(Base):
    def test_snapshot_is_stored_privately(self):
        path = cu.record_status(FULL, NOW)
        self.assertEqual(path.name, FULL["session_id"] + ".json")
        self.assertMode(path, 0o600)
        rec = json.loads(path.read_text())
        self.assertEqual(rec["status"], FULL)
        self.assertEqual(rec["response_at"], NOW)
        self.assertEqual(rec["limits"]["five_hour"],
                         {"used_percentage": 34.4, "resets_at": FIVE_RESET, "seen_at": NOW})

    def test_statusline_prints_nothing_by_default(self):
        code, out, err = run_main(["statusline"], json.dumps(FULL))
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertTrue(cu.session_path(FULL["session_id"]).exists())

    def test_statusline_print(self):
        code, out, _ = run_main(["statusline", "--print"], json.dumps(FULL))
        self.assertEqual(code, 0)
        self.assertRegex(out.strip(), r"^ctx 810k free \(81%\) · 5h 34% → (\w{3} )?\d\d:\d\d · 7d 12%$")

    def test_non_ascii_is_read_as_utf8_and_reported_as_ascii(self):
        run_main(["statusline"], json.dumps(status(session_name="Überblick → 2"), ensure_ascii=False),
                 stdin_encoding="cp1252")  # a Windows locale
        rec = json.loads(cu.session_path(FULL["session_id"]).read_text(encoding="utf-8"))
        self.assertEqual(rec["status"]["session_name"], "Überblick → 2")
        cu.record_status(status(session_name="Überblick → 2"), cu.time.time())
        _, out, _ = run_main(["report", "--json"], "")
        self.assertTrue(out.isascii())
        self.assertEqual(json.loads(out)["sessions"][0]["title"], "Überblick → 2")

    def test_garbage_input_is_silent(self):
        for text in ("", "not json", "[1, 2]", '{"session_id": "../../etc/passwd"}'):
            self.assertEqual(run_main(["statusline"], text), (0, "", ""))
            self.assertEqual(run_main(["session-end"], text), (0, "", ""))
        self.assertEqual(cu.load_records(), {})

    def test_rerun_without_new_response_keeps_measurement_time(self):
        cu.record_status(FULL, NOW)
        cu.record_status(FULL, NOW + 600)  # e.g. the prompt cache expired, nothing new was asked
        rec = json.loads(cu.session_path(FULL["session_id"]).read_text())
        self.assertEqual(rec["written_at"], NOW + 600)
        self.assertEqual(rec["response_at"], NOW)
        self.assertEqual(rec["limits"]["five_hour"]["seen_at"], NOW)

        newer = status(cost={**FULL["cost"], "total_api_duration_ms": 25000})
        cu.record_status(newer, NOW + 900)
        rec = json.loads(cu.session_path(FULL["session_id"]).read_text())
        self.assertEqual(rec["response_at"], NOW + 900)

    def test_dropped_window_is_kept_and_reported_as_reset(self):
        cu.record_status(FULL, NOW)
        after = NOW + 3 * 3600  # past five_hour.resets_at; Claude Code dropped the window
        dropped = status(rate_limits={"seven_day": FULL["rate_limits"]["seven_day"]})
        cu.record_status(dropped, after)
        five = cu.build_report(after)["limits"]["five_hour"]
        self.assertTrue(five["expired"])
        self.assertEqual(five["resets_at"], FIVE_RESET)

    def test_first_sight_takes_the_transcript_time(self):
        transcript = Path(self.tmp.name) / "t.jsonl"
        transcript.write_text("{}\n")
        os.utime(transcript, (NOW - 3600, NOW - 3600))
        cu.record_status(status(transcript_path=str(transcript)), NOW)
        (s,) = cu.build_report(NOW)["sessions"]
        self.assertEqual(s["last_response_at"], NOW - 3600)
        self.assertEqual(s["state"], "idle")
        cu.record_status(status(transcript_path=str(transcript), prompt_id="next"), NOW + 5)
        self.assertEqual(cu.build_report(NOW + 5)["sessions"][0]["state"], "active")

    def test_early_session_without_numbers(self):
        cu.record_status(EARLY, NOW)
        report = cu.build_report(NOW)
        self.assertEqual(report["limits"], {"five_hour": None, "seven_day": None, "spend_limit": None,
                                            "fable": None})
        (s,) = report["sessions"]
        self.assertEqual(s["context"]["free_tokens"], None)
        self.assertEqual(s["title"], "other")
        self.assertIn("context not measured yet", cu.report_text(report))


class Reading(Base):
    def test_session_view(self):
        cu.record_status(FULL, NOW)
        (s,) = cu.build_report(NOW + 60)["sessions"]
        self.assertEqual(s["title"], "example-app")
        self.assertEqual(s["model"], "Opus")
        self.assertEqual(s["state"], "active")
        self.assertEqual(cu.session_view("x", {"status": status(model={"display_name": "Opus 5.5 (1M context)"})},
                                         NOW)["model_short"], "Opus 5.5")
        self.assertEqual(s["context"]["size"], 1_000_000)
        self.assertEqual(s["context"]["free_tokens"], 810_000)
        self.assertEqual(s["cost_usd"], 1.2345)

    def test_session_name_wins_over_folder(self):
        cu.record_status(status(session_name="widget work"), NOW)
        self.assertEqual(cu.build_report(NOW)["sessions"][0]["title"], "widget work")

    def test_context_from_current_usage_when_percentages_missing(self):
        ctx = dict(FULL["context_window"], used_percentage=None, remaining_percentage=None)
        view = cu.context_view(ctx)
        self.assertAlmostEqual(view["used_percentage"], 18.8)
        self.assertAlmostEqual(view["free_tokens"], 812_000)

    def test_highest_concurrent_reading_of_the_newest_window_wins(self):
        a = with_limits(status(session_id="a"), five=(30.0, FIVE_RESET), seven=(10.0, 1790300000))
        b = with_limits(status(session_id="b"), five=(34.4, FIVE_RESET + 5), seven=(12.0, 1790300000))
        old = with_limits(status(session_id="old"), five=(95.0, FIVE_RESET - 5 * 3600))
        cu.record_status(b, NOW - 120)
        cu.record_status(a, NOW)  # written last, but its reading is lower: it is older
        cu.record_status(old, NOW)  # previous window, however high
        limits = cu.build_report(NOW)["limits"]
        self.assertEqual(limits["five_hour"]["used_percentage"], 34.4)
        self.assertEqual(limits["five_hour"]["session_id"], "b")
        self.assertEqual(limits["five_hour"]["as_of"], NOW - 120)
        self.assertFalse(limits["five_hour"]["expired"])
        self.assertEqual(limits["seven_day"]["used_percentage"], 12.0)

    def test_usage_reset_lowers_the_reading_within_a_window(self):
        seven_reset = NOW + 40 * 3600  # a usage reset keeps the window's resets_at
        before = with_limits(status(session_id="before"), seven=(91.0, seven_reset))
        after = with_limits(status(session_id="after"), seven=(14.0, seven_reset))
        cu.record_status(before, NOW - 2 * 3600)
        cu.record_status(after, NOW)
        seven = cu.build_report(NOW)["limits"]["seven_day"]
        self.assertEqual(seven["used_percentage"], 14.0)
        self.assertEqual(seven["session_id"], "after")
        self.assertEqual(seven["as_of"], NOW)

    def test_usage_reset_within_the_concurrent_window(self):
        def reading(session_id, used, seen_at):  # a new response, so a new prompt_id
            s = status(session_id=session_id, prompt_id=f"{session_id}-{seen_at}")
            cu.record_status(with_limits(s, five=(used, FIVE_RESET)), seen_at)

        reading("before", 95.0, NOW - 120)
        reading("after", 4.0, NOW)  # two minutes later: far below, so a reset rather than a late report
        self.assertEqual(cu.build_report(NOW)["limits"]["five_hour"]["used_percentage"], 4.0)

        reading("before", 15.0, NOW - 120)
        reading("after", 0.0, NOW)  # a small reset looks like a late report until 15 is CONCURRENT old
        self.assertEqual(cu.build_report(NOW)["limits"]["five_hour"]["used_percentage"], 15.0)
        reading("after", 0.0, NOW - 120 + cu.CONCURRENT + 1)
        self.assertEqual(cu.build_report(NOW + cu.CONCURRENT)["limits"]["five_hour"]["used_percentage"], 0.0)

    def test_idle_and_ended(self):
        cu.record_status(FULL, NOW)
        cu.record_status(EARLY, NOW)
        cu.mark_ended({"session_id": EARLY["session_id"], "reason": "prompt_input_exit"}, NOW + 60)
        later = NOW + cu.IDLE_AFTER + 60
        sessions = {s["session_id"]: s for s in cu.build_report(later)["sessions"]}
        self.assertEqual(sessions[FULL["session_id"]]["state"], "idle")
        self.assertEqual(sessions[EARLY["session_id"]]["state"], "ended")
        self.assertEqual(sessions[EARLY["session_id"]]["end_reason"], "prompt_input_exit")
        self.assertNotIn(EARLY["session_id"],
                         [s["session_id"] for s in cu.build_report(NOW + cu.LIST_ENDED_FOR + 120)["sessions"]])

    def test_session_end_cli_marks_the_file(self):
        cu.record_status(FULL, NOW)
        code, out, _ = run_main(["session-end"], json.dumps({"session_id": FULL["session_id"], "reason": "clear"}))
        self.assertEqual((code, out), (0, ""))
        rec = json.loads(cu.session_path(FULL["session_id"]).read_text())
        self.assertEqual(rec["end_reason"], "clear")

    def test_listing_and_pruning(self):
        cu.record_status(FULL, NOW)
        self.assertEqual(len(cu.build_report(NOW + cu.LIST_IDLE_FOR - 60)["sessions"]), 1)
        report = cu.build_report(NOW + cu.LIST_IDLE_FOR + 60)
        self.assertEqual(report["sessions"], [])
        self.assertIsNotNone(report["limits"]["seven_day"])  # still the newest reading there is
        cu.build_report(NOW + cu.KEEP_FILES_FOR + 60)
        self.assertFalse(cu.session_path(FULL["session_id"]).exists())

    def test_report_json_cli(self):
        cu.record_status(FULL, cu.time.time())  # the CLI reports at the real clock
        code, out, _ = run_main(["report", "--json"], "")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["sessions"][0]["model"], "Opus")
        self.assertFalse(report["live"]["available"])  # CLAUDE_USAGE_CLAUDE names no command
        self.assertIn("can't run", report["live"]["error"])


def agent(session_id, kind="interactive", **fields):
    """One entry of `claude agents --json`."""
    return {"sessionId": session_id, "kind": kind, "cwd": "/home/someone/work",
            "startedAt": 1790000000000, **fields}


class PlanUsage(Base):
    """The per-model limits: Claude Code's answer to a `get_usage` control request."""

    def usage(self, **changes):
        answer = copy.deepcopy(GET_USAGE)
        answer["rate_limits"].update(changes)
        return cu.parse_plan_usage(answer)

    def test_answer_is_parsed(self):
        usage = self.usage()
        self.assertTrue(usage["available"])
        self.assertEqual(usage["windows"]["five_hour"]["used_percentage"], 4)
        self.assertEqual(usage["windows"]["seven_day"]["resets_at"], 1790773601)  # ...40.55, rounded
        (fable,) = usage["models"]
        self.assertEqual((fable["display_name"], fable["used_percentage"]), ("Fable", 2))
        self.assertEqual((fable["weekly_used"], fable["weekly_allowance"]), (1, 50))

    def test_no_model_limits(self):
        self.assertEqual(self.usage(model_scoped=[])["models"], [])
        answer = copy.deepcopy(GET_USAGE)
        del answer["rate_limits"]["model_scoped"]
        del answer["rate_limits"]["weekly_scoped_shares"]
        self.assertEqual(cu.parse_plan_usage(answer)["models"], [])
        # a share that points nowhere, a model without a figure
        usage = self.usage(weekly_scoped_shares=[{"limit_index": 9}, "x"],
                           model_scoped=[{"display_name": "Fable", "utilization": 7, "resets_at": None},
                                         {"display_name": "Other", "utilization": None}, 3])
        self.assertEqual(usage["models"], [{"display_name": "Fable", "used_percentage": 7, "resets_at": None,
                                            "weekly_used": None, "weekly_allowance": None}])

    def test_account_without_plan_limits(self):
        usage = cu.parse_plan_usage({"rate_limits_available": False, "rate_limits": None})
        self.assertEqual(usage, {"available": False, "windows": {}, "models": []})

    def test_report_without_a_reading(self):
        report = cu.build_report(NOW)
        self.assertIsNone(report["limits"]["fable"])
        self.assertEqual(report["model_limits"], [])
        self.assertEqual(report["plan_usage"], {"available": None, "error": None})

    def test_report_shows_fable(self):
        report = cu.build_report(NOW, usage=lambda now: cu.refresh_plan_usage(now, fetch=lambda: (self.usage(), None)))
        fable = report["limits"]["fable"]
        self.assertEqual(fable["used_percentage"], 2)
        self.assertEqual(fable["as_of"], NOW)
        self.assertFalse(fable["expired"])
        self.assertFalse(fable["stale"])
        self.assertEqual(report["model_limits"], [fable])
        self.assertIn("Fable    2%", cu.report_text(report))
        self.assertIn("1 of its 50 points of the 7-day limit", cu.report_text(report))
        self.assertMode(cu.plan_usage_path(), 0o600)
        # a report that doesn't ask shows the stored reading
        self.assertEqual(cu.build_report(NOW + 60)["limits"]["fable"], fable)
        # and a window that has reset since reads expired
        self.assertTrue(cu.build_report(NOW + 10 * 86400)["limits"]["fable"]["expired"])

    def test_asked_again_only_when_old(self):
        calls = []

        def fetch():
            calls.append(1)
            return self.usage(), None

        cu.refresh_plan_usage(NOW, fetch)
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_EVERY - 1, fetch)
        self.assertEqual(len(calls), 1)
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_EVERY, fetch)
        self.assertEqual(len(calls), 2)

    def test_failed_refresh_keeps_the_last_reading(self):
        cu.refresh_plan_usage(NOW, lambda: (self.usage(), None))
        later = NOW + cu.PLAN_USAGE_EVERY
        report = cu.build_report(later, usage=lambda now: cu.refresh_plan_usage(now, lambda: (None, "no answer")))
        fable = report["limits"]["fable"]
        self.assertEqual((fable["used_percentage"], fable["as_of"]), (2, NOW))
        self.assertTrue(fable["stale"])
        self.assertEqual(report["plan_usage"]["error"], "no answer")
        self.assertIn("(stale)", cu.report_text(report))
        # the next good answer clears it
        report = cu.build_report(later * 2, usage=lambda now: cu.refresh_plan_usage(now, lambda: (self.usage(), None)))
        self.assertFalse(report["limits"]["fable"]["stale"])
        self.assertIsNone(report["plan_usage"]["error"])

    def test_account_without_limits_is_asked_rarely(self):
        calls = []

        def fetch():
            calls.append(1)
            return {"available": False, "windows": {}, "models": []}, None

        cu.refresh_plan_usage(NOW, fetch)
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_EVERY, fetch)
        self.assertEqual(len(calls), 1)
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_RETRY_UNAVAILABLE, fetch)
        self.assertEqual(len(calls), 2)

    def test_answer_without_limits_after_a_reading_is_a_failed_refresh(self):
        # As on waking from suspend: the next try comes after PLAN_USAGE_EVERY, not an hour.
        empty = {"available": False, "windows": {}, "models": []}
        cu.refresh_plan_usage(NOW, lambda: (self.usage(), None))
        later = NOW + cu.PLAN_USAGE_EVERY
        report = cu.build_report(later, usage=lambda now: cu.refresh_plan_usage(now, lambda: (empty, None)))
        fable = report["limits"]["fable"]
        self.assertEqual((fable["used_percentage"], fable["as_of"]), (2, NOW))
        self.assertTrue(fable["stale"])
        self.assertEqual(report["plan_usage"], {"available": True, "error": cu.PLAN_USAGE_NO_LIMITS})
        report = cu.build_report(later + cu.PLAN_USAGE_EVERY,
                                 usage=lambda now: cu.refresh_plan_usage(now, lambda: (self.usage(), None)))
        self.assertFalse(report["limits"]["fable"]["stale"])
        self.assertIsNone(report["plan_usage"]["error"])

    def test_two_answers_without_limits_mean_none(self):
        calls = []

        def fetch():
            calls.append(1)
            return {"available": False, "windows": {}, "models": []}, None

        cu.refresh_plan_usage(NOW, lambda: (self.usage(), None))
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_EVERY, fetch)
        stored = cu.refresh_plan_usage(NOW + 2 * cu.PLAN_USAGE_EVERY, fetch)
        self.assertEqual(len(calls), 2)
        self.assertIs(stored["available"], False)
        self.assertEqual(stored["models"], [])
        self.assertIsNone(stored["error"])
        cu.refresh_plan_usage(NOW + 3 * cu.PLAN_USAGE_EVERY, fetch)
        self.assertEqual(len(calls), 2)

    def test_fetch_reads_the_control_response(self):
        lines = [json.dumps({"type": "system", "subtype": "init"}), "not json",
                 json.dumps({"type": "control_response", "response": {
                     "subtype": "success", "request_id": "claude-usage", "response": GET_USAGE}})]
        done = subprocess.CompletedProcess([], 0, stdout="\n".join(lines).encode(), stderr=b"")
        with mock.patch.object(cu.subprocess, "run", return_value=done) as run:
            usage, error = cu.fetch_plan_usage()
        self.assertIsNone(error)
        self.assertEqual(usage["models"][0]["display_name"], "Fable")
        argv = run.call_args.args[0]
        self.assertIn("--no-session-persistence", argv)
        self.assertIn("--strict-mcp-config", argv)
        self.assertNotIn("--mcp-config", argv)
        request = json.loads(run.call_args.kwargs["input"])
        self.assertEqual(request["request"], {"subtype": "get_usage", "skip_behaviors": True})

    def test_fetch_failures(self):
        refused = json.dumps({"type": "control_response", "response": {
            "subtype": "error", "request_id": "claude-usage", "error": "secret detail"}})
        for stdout, said in ((refused.encode(), "update it"), (b"", "answered nothing")):
            done = subprocess.CompletedProcess([], 1, stdout=stdout, stderr=b"")
            with mock.patch.object(cu.subprocess, "run", return_value=done):
                usage, error = cu.fetch_plan_usage()
            self.assertIsNone(usage)
            self.assertIn(said, error)
            self.assertNotIn("secret", error)
        with mock.patch.object(cu.subprocess, "run", side_effect=subprocess.TimeoutExpired("claude", 1)):
            self.assertIn("no usage answer", cu.fetch_plan_usage()[1])
        with mock.patch.object(cu.subprocess, "run", side_effect=FileNotFoundError(2, "No such file")):
            self.assertIn("can't run", cu.fetch_plan_usage()[1])

    def test_status_line_shows_a_fresh_reading(self):
        cu.refresh_plan_usage(NOW, lambda: (self.usage(), None))
        self.assertIn("Fable 2%", cu.status_line_text(FULL, NOW + 60))
        self.assertNotIn("Fable", cu.status_line_text(FULL, NOW + cu.PLAN_USAGE_FRESH))


class UsageWindows(Base):
    """The 5-hour and 7-day figures of the `get_usage` answer, one more reading beside the status
    lines'. Headless sessions run no status line, so without it an expired reading would stay."""

    usage = PlanUsage.usage

    def ask(self, at, five_used, five_reset):
        five = {"utilization": five_used, "resets_at": five_reset}
        cu.refresh_plan_usage(at, lambda: (self.usage(five_hour=five), None), every=0)

    def test_an_answer_after_a_reset_replaces_the_expired_reading(self):
        cu.record_status(with_limits(FULL, five=(88.0, FIVE_RESET)), NOW)
        self.ask(FIVE_RESET + 60, 0, None)  # no window open: Claude Code names no reset time
        report = cu.build_report(FIVE_RESET + 120)
        five = report["limits"]["five_hour"]
        self.assertEqual((five["used_percentage"], five["resets_at"], five["as_of"]), (0, None, FIVE_RESET + 60))
        self.assertEqual((five["session_id"], five["source"], five["expired"]), (None, "usage", False))
        self.assertIn("5-hour   0%", cu.report_text(report))
        # an answer from before the reset doesn't hide it
        self.ask(FIVE_RESET - 60, 88, FIVE_RESET)
        self.assertTrue(cu.build_report(FIVE_RESET + 120)["limits"]["five_hour"]["expired"])

    def test_within_a_window_the_answer_counts_like_a_session(self):
        cu.record_status(with_limits(status(session_id="a"), five=(40.0, FIVE_RESET)), NOW - 120)
        self.ask(NOW, 90, FIVE_RESET)  # headless sessions used what the status line can't see
        five = cu.build_report(NOW)["limits"]["five_hour"]
        self.assertEqual((five["used_percentage"], five["source"]), (90, "usage"))
        self.ask(NOW, 30, FIVE_RESET)  # concurrent and lower: a late answer, not a reset
        self.assertEqual(cu.build_report(NOW)["limits"]["five_hour"]["used_percentage"], 40.0)
        later = NOW + cu.CONCURRENT + 1
        cu.record_status(with_limits(status(session_id="a", prompt_id="p2"), five=(45.0, FIVE_RESET)), later)
        five = cu.build_report(later)["limits"]["five_hour"]
        self.assertEqual((five["used_percentage"], five["source"], five["session_id"]), (45.0, "statusline", "a"))

    def test_a_window_opened_after_the_answer_wins(self):
        self.ask(NOW - 600, 0, None)
        cu.record_status(with_limits(FULL, five=(5.0, FIVE_RESET)), NOW)
        self.assertEqual(cu.build_report(NOW)["limits"]["five_hour"]["used_percentage"], 5.0)

    def test_fresh_asks_once_a_minute(self):
        calls = []

        def fetch():
            calls.append(1)
            return self.usage(), None

        cu.refresh_plan_usage(NOW, fetch)
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_FRESH_EVERY - 1, fetch, every=cu.PLAN_USAGE_FRESH_EVERY)
        self.assertEqual(len(calls), 1)
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_FRESH_EVERY, fetch, every=cu.PLAN_USAGE_FRESH_EVERY)
        self.assertEqual(len(calls), 2)

    def test_fresh_on_the_command_line(self):
        cu.refresh_plan_usage(cu.time.time() - 30, lambda: (self.usage(), None))
        before = json.loads(cu.plan_usage_path().read_text())["attempted_at"]
        run_main(["report", "--json", "--fresh"], "")  # asked 30 s ago: not again
        self.assertEqual(json.loads(cu.plan_usage_path().read_text())["attempted_at"], before)
        cu.refresh_plan_usage(cu.time.time() - 61, lambda: (self.usage(), None), every=0)
        code, out, _ = run_main(["report", "--json", "--fresh"], "")
        self.assertEqual(code, 0)
        self.assertIn("can't run", json.loads(out)["plan_usage"]["error"])  # it asked (no claude here)
        with self.assertRaises(SystemExit):
            run_main(["report", "--fresh", "--no-fetch"], "")


class Log(Base):
    def lines(self):
        path = cu.log_path()
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_off_by_default(self):
        cu.record_status(FULL, NOW)
        cu.refresh_plan_usage(NOW, lambda: (cu.parse_plan_usage(GET_USAGE), None))
        self.assertEqual(self.lines(), [])
        self.assertIn("logging is off", run_main(["log"], "")[1])

    def test_one_line_per_response(self):
        self.assertIn("logging is on", run_main(["log", "on"], "")[1])
        cu.record_status(FULL, NOW)
        cu.record_status(FULL, NOW + 5)            # the status line ran again with nothing new
        cu.record_status(status(prompt_id="next"), NOW + 10)
        # no new response: an idle session whose 5-hour window Claude Code has dropped meanwhile
        cu.record_status(with_limits(status(prompt_id="next"), seven=(12.0, FIVE_RESET)), NOW + 15)
        lines = self.lines()
        self.assertEqual([entry["t"] for entry in lines], [NOW, NOW + 10])
        first = lines[0]
        self.assertEqual(first["source"], "statusline")
        self.assertEqual(first["session"], FULL["session_id"])
        self.assertEqual(first["model"], FULL["model"]["id"])
        self.assertEqual(first["limits"]["five_hour"], {"used_percentage": 34.4, "resets_at": FIVE_RESET})
        self.assertNotIn(FULL["cwd"], cu.log_path().read_text())
        self.assertMode(cu.log_path(), 0o600)

    def test_usage_readings_are_logged(self):
        run_main(["log", "on"], "")
        cu.refresh_plan_usage(NOW, lambda: (cu.parse_plan_usage(GET_USAGE), None))
        cu.refresh_plan_usage(NOW + cu.PLAN_USAGE_EVERY, lambda: (None, "no answer"))
        (entry,) = self.lines()
        self.assertEqual(entry["source"], "usage")
        self.assertEqual(entry["models"][0]["used_percentage"], 2)
        self.assertEqual(entry["limits"]["seven_day"]["used_percentage"], 40)

    def test_off_again(self):
        run_main(["log", "on"], "")
        run_main(["log", "off"], "")
        cu.record_status(FULL, NOW)
        self.assertEqual(self.lines(), [])


class Live(Base):
    @staticmethod
    def listing(*entries):
        return lambda: (list(entries), None)

    def fake_claude(self, body):
        path = Path(self.tmp.name) / "claude"
        path.write_text(f"#!{sys.executable}\nimport sys\n{body}\n")
        path.chmod(0o755)
        if cu.ON_WINDOWS:  # no shebang lines: a batch file, like the claude.cmd npm installs
            script, path = path, path.with_suffix(".cmd")
            path.write_text(f'@"{sys.executable}" "{script}" %*\n')
        os.environ["CLAUDE_USAGE_CLAUDE"] = str(path)  # setUp's patch.dict puts the old value back

    def test_agent_view(self):
        cases = [
            (agent("a", pid=1, status="busy"), True, "working", None),
            (agent("a", pid=1, status="waiting", waitingFor="permission prompt"),
             True, "needs_input", "permission prompt"),
            (agent("a", pid=1, status="idle"), True, "ready", None),
            (agent("a"), False, None, None),  # an interactive session without a process
            (agent("a", "background", state="working", pid=1, status="idle"), True, "working", None),
            (agent("a", "background", state="failed", pid=1, status="idle"), True, "needs_input", "failed"),
            (agent("a", "background", state="done", pid=1, status="idle"), True, "ready", None),
            (agent("a", "background", state="blocked"), True, "needs_input", None),  # process gone
            (agent("a", "background", state="stopped"), False, None, None),
            (agent("a", "background", state="done", pid=1, status="waiting", waitingFor="dialog open"),
             True, "needs_input", "dialog open"),
        ]
        for entry, live, activity, waiting_for in cases:
            with self.subTest(entry=entry):
                view = cu.agent_view(entry)
                self.assertEqual((view["live"], view["activity"], view["waiting_for"]),
                                 (live, activity, waiting_for))

    def test_open_sessions_get_their_activity_and_needs_you_comes_first(self):
        cu.record_status(FULL, NOW)
        cu.record_status(EARLY, NOW - 600)  # older, so it would come second
        report = cu.build_report(NOW + 120, self.listing(
            agent(FULL["session_id"], pid=11, status="idle"),
            agent(EARLY["session_id"], pid=12, status="waiting", waitingFor="permission prompt")))
        self.assertEqual(report["live"], {"available": True, "error": None})
        first, second = report["sessions"]
        self.assertEqual((first["session_id"], first["activity"], first["waiting_for"]),
                         (EARLY["session_id"], "needs_input", "permission prompt"))
        self.assertEqual((second["activity"], second["live"], second["kind"]), ("ready", True, "interactive"))

    def test_a_session_missing_from_the_list_was_closed(self):
        cu.record_status(FULL, NOW)
        empty = self.listing()
        (s,) = cu.build_report(NOW + cu.LISTING_GRACE - 5, empty)["sessions"]
        self.assertEqual((s["state"], s["live"]), ("active", None))  # it may have only just started
        (s,) = cu.build_report(NOW + cu.LISTING_GRACE + 5, empty)["sessions"]
        self.assertEqual((s["state"], s["live"], s["ended_at"], s["activity"]), ("ended", False, None, None))
        self.assertEqual(cu.build_report(NOW + cu.LIST_ENDED_FOR + 60, empty)["sessions"], [])

    def test_an_open_session_stays_listed(self):
        cu.record_status(FULL, NOW)
        later = NOW + cu.LIST_IDLE_FOR + 3600
        (s,) = cu.build_report(later, self.listing(agent(FULL["session_id"], pid=11, status="idle")))["sessions"]
        self.assertEqual((s["state"], s["activity"]), ("idle", "ready"))
        self.assertEqual(cu.build_report(later)["sessions"], [])  # without the list, as before

    def test_session_end_wins_over_the_list(self):
        # After /clear the old id has ended, though the list may still name it for a moment.
        cu.record_status(FULL, NOW)
        cu.mark_ended({"session_id": FULL["session_id"], "reason": "clear"}, NOW + 10)
        (s,) = cu.build_report(NOW + 20, self.listing(agent(FULL["session_id"], pid=11, status="busy")))["sessions"]
        self.assertEqual((s["state"], s["live"], s["activity"]), ("ended", False, None))

    def test_a_fresh_blocked_session_is_ready(self):
        # A background session just /clear'ed reads "blocked" until its first prompt.
        cu.record_status(FULL, NOW)   # has had a prompt
        cu.record_status(EARLY, NOW)  # hasn't
        blocked = dict(kind="background", state="blocked", pid=1, status="idle")
        sessions = {s["session_id"]: s for s in cu.build_report(NOW + 10, self.listing(
            agent(FULL["session_id"], **blocked), agent(EARLY["session_id"], **blocked)))["sessions"]}
        self.assertEqual(sessions[FULL["session_id"]]["activity"], "needs_input")
        self.assertEqual(sessions[EARLY["session_id"]]["activity"], "ready")
        (s,) = [s for s in cu.build_report(NOW + 10, self.listing(
            agent(EARLY["session_id"], **dict(blocked, status="waiting", waitingFor="dialog open"))))["sessions"]
                if s["session_id"] == EARLY["session_id"]]
        self.assertEqual((s["activity"], s["waiting_for"]), ("needs_input", "dialog open"))

    def test_without_the_list_nothing_changes(self):
        cu.record_status(FULL, NOW)
        report = cu.build_report(NOW, lambda: (None, "the claude command was not found"))
        self.assertEqual(report["live"], {"available": False, "error": "the claude command was not found"})
        (s,) = report["sessions"]
        self.assertEqual((s["state"], s["live"], s["activity"], s["waiting_for"]), ("active", None, None, None))
        self.assertIn("session states unavailable: the claude command was not found", cu.report_text(report))

    def test_text_report(self):
        for session_id, at in (("w", NOW), ("n", NOW), ("r", NOW - 120), ("c", NOW - 600)):
            cu.record_status(status(session_id=session_id, session_name=f"{session_id}-session"), at)
        report = cu.build_report(NOW + 120, self.listing(
            agent("w", pid=1, status="busy"),
            agent("n", pid=2, status="waiting", waitingFor="input needed"),
            agent("r", pid=3, status="idle")))
        lines = {line.split()[0]: line for line in cu.report_text(report).splitlines() if "-session" in line}
        self.assertIn(" working ", lines["w-session"])
        self.assertIn(" needs you (input needed) ", lines["n-session"])
        self.assertIn(" ready 4m ago ", lines["r-session"])
        self.assertIn(" closed ", lines["c-session"])

        cu.mark_ended({"session_id": "r", "reason": "clear"}, NOW + 60)
        text = cu.report_text(cu.build_report(NOW + 120, self.listing()))
        self.assertIn(" cleared 1m ago ", [line for line in text.splitlines() if "r-session" in line][0])

    def test_fetch_agents(self):
        self.fake_claude("assert sys.argv[1:] == ['agents', '--json'], sys.argv\n"
                         "print('[{\"sessionId\": \"a\", \"pid\": 1}, 3]')")
        self.assertEqual(cu.fetch_agents(), ([{"sessionId": "a", "pid": 1}], None))

        disabled = "'claude agents --json' is disabled by CLAUDE_CODE_DISABLE_AGENT_VIEW."
        self.fake_claude(f"sys.stderr.write({disabled!r} + '\\n'); sys.exit(1)")
        self.assertEqual(cu.fetch_agents(), (None, disabled))

        self.fake_claude("print('Welcome to Claude Code')")
        entries, error = cu.fetch_agents()
        self.assertIsNone(entries)
        self.assertIn("other than a list", error)

        os.environ["CLAUDE_USAGE_CLAUDE"] = str(Path(self.tmp.name) / "missing")
        entries, error = cu.fetch_agents()
        self.assertIsNone(entries)
        self.assertIn("can't run", error)

    def test_fetch_agents_gives_up_on_a_hanging_command(self):
        self.fake_claude("import time; time.sleep(5)")
        with mock.patch.object(cu, "AGENTS_TIMEOUT", 0.5):
            entries, error = cu.fetch_agents()
        self.assertIsNone(entries)
        self.assertIn("no answer", error)

    def test_claude_command(self):
        del os.environ["CLAUDE_USAGE_CLAUDE"]
        home = Path(self.tmp.name) / "home"
        with mock.patch.object(cu.shutil, "which", return_value=None), \
                mock.patch.object(cu.Path, "home", return_value=home):
            self.assertEqual(cu.fetch_agents(), (None, "the claude command was not found"))
            installed = home / ".local" / "bin" / ("claude.exe" if cu.ON_WINDOWS else "claude")
            installed.parent.mkdir(parents=True)
            installed.touch()
            self.assertEqual(cu.claude_command(), str(installed))


class Settings(Base):
    def settings(self):
        return json.loads(cu.claude_settings_path().read_text())

    def write_settings(self, data):
        path = cu.claude_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def test_configure_keeps_everything_else_and_is_idempotent(self):
        self.write_settings({"model": "opus[1m]", "hooks": {"SessionEnd": [
            {"matcher": "", "hooks": [{"type": "command", "command": "other-tool end"}]}]}})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cu.configure("/x/claude-usage"), 0)
            self.assertEqual(cu.configure("/x/claude-usage"), 0)
        data = self.settings()
        self.assertEqual(data["model"], "opus[1m]")
        self.assertEqual(data["statusLine"], {"type": "command", "command": "/x/claude-usage statusline"})
        commands = [h["command"] for g in data["hooks"]["SessionEnd"] for h in g["hooks"]]
        self.assertEqual(commands, ["other-tool end", "/x/claude-usage session-end"])
        backups = list(cu.claude_settings_path().parent.glob("settings.json.bak-*"))
        self.assertEqual(len(backups), 1)  # the second run changed nothing, so wrote nothing

    def test_settings_keep_their_file_mode(self):
        self.write_settings({"model": "opus[1m]"})
        cu.claude_settings_path().chmod(0o644)
        with redirect_stdout(io.StringIO()):
            cu.configure("/x/claude-usage")
        self.assertMode(cu.claude_settings_path(), 0o644)

    def test_settings_write_without_fchmod(self):  # Windows before Python 3.13
        self.write_settings({"model": "opus[1m]"})
        fchmod = getattr(os, "fchmod", None)
        if fchmod:
            del os.fchmod
        try:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cu.configure("/x/claude-usage"), 0)
        finally:
            if fchmod:
                os.fchmod = fchmod
        self.assertEqual(self.settings()["statusLine"]["command"], "/x/claude-usage statusline")

    def test_foreign_status_line_is_left_alone(self):
        self.write_settings({"statusLine": {"type": "command", "command": "~/.claude/statusline.sh"}})
        with redirect_stderr(io.StringIO()):
            self.assertEqual(cu.configure("/x/claude-usage"), 1)
        self.assertEqual(self.settings()["statusLine"]["command"], "~/.claude/statusline.sh")

    def test_a_shared_session_end_group_keeps_the_other_hook(self):
        shared = {"matcher": "", "hooks": [{"type": "command", "command": "other-tool end"},
                                           {"type": "command", "command": "/x/claude-usage session-end"}]}
        self.write_settings({"hooks": {"SessionEnd": [shared]}})
        with redirect_stdout(io.StringIO()):
            cu.configure("/x/claude-usage")
        groups = self.settings()["hooks"]["SessionEnd"]
        self.assertEqual([[h["command"] for h in g["hooks"]] for g in groups],
                         [["other-tool end"], ["/x/claude-usage session-end"]])
        self.write_settings({"hooks": {"SessionEnd": [shared]}})
        with redirect_stdout(io.StringIO()):
            cu.unconfigure()
        self.assertEqual(self.settings(), {"hooks": {"SessionEnd": [
            {"matcher": "", "hooks": [{"type": "command", "command": "other-tool end"}]}]}})

    @unittest.skipIf(cu.ON_WINDOWS, "install.sh is for Linux and macOS")
    def test_commands_run_from_a_home_with_a_space(self):
        home = Path(self.tmp.name) / "John Smith"
        installed = home / ".local" / "bin" / "claude-usage"
        installed.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, installed)
        installed.chmod(0o755)
        with mock.patch.dict(os.environ, {"HOME": str(home)}), redirect_stdout(io.StringIO()):
            cu.configure()
        data = self.settings()
        for command, stdin in ((data["statusLine"]["command"], FULL),
                               (data["hooks"]["SessionEnd"][0]["hooks"][0]["command"],
                                {"session_id": FULL["session_id"], "reason": "clear"})):
            run = subprocess.run(["sh", "-c", command], input=json.dumps(stdin), text=True,
                                 capture_output=True)
            self.assertEqual((run.returncode, run.stderr), (0, ""), command)
        self.assertEqual(json.loads(cu.session_path(FULL["session_id"]).read_text())["end_reason"], "clear")

    def test_unconfigure_removes_only_ours(self):
        self.write_settings({"model": "opus[1m]"})
        with redirect_stdout(io.StringIO()):
            cu.configure("python3 /x/claude_usage.py")
            cu.unconfigure()
        self.assertEqual(self.settings(), {"model": "opus[1m]"})


class Windows(Base):
    def setUp(self):
        super().setUp()
        self.windows = mock.patch.object(cu, "ON_WINDOWS", True)
        self.windows.start()

    def tearDown(self):
        self.windows.stop()
        super().tearDown()

    def test_state_dir_is_under_local_app_data(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "/c/Users/me/AppData/Local"}):
            del os.environ["CLAUDE_USAGE_STATE_DIR"]
            self.assertEqual(cu.state_dir(), Path("/c/Users/me/AppData/Local/claude-usage"))

    def test_command_works_in_git_bash_and_powershell(self):
        for which, launcher in (("C:/Windows/py.exe", "py"), (None, "python")):
            with mock.patch.object(cu.shutil, "which", return_value=which):
                command = cu.default_command()
            self.assertEqual(command, f'{launcher} "{SCRIPT.as_posix()}"')
            self.assertNotIn("\\", command)
            self.assertTrue(cu.is_ours(f"{command} statusline", "statusline"))
            self.assertTrue(cu.is_ours(f"{command} session-end", "session-end"))


if __name__ == "__main__":
    unittest.main()
