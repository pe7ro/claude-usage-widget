#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
"""Read signed-in Codex plan limits through the local app-server stdio protocol."""

import argparse
import contextlib
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time

VERSION = 1
TIMEOUT = 10
WINDOWS = {300: "five_hour", 10080: "seven_day"}
# What the app-server answers a method it doesn't have, as an older CLI does this one.
INVALID_REQUEST = (-32600, -32601)


def blank_report(now=None):
    return {"version": VERSION, "generated_at": time.time() if now is None else now,
            "available": False, "status": "error", "error": None,
            "limits": {"five_hour": None, "seven_day": None}}


def parse_limits(result, now):
    report = blank_report(now)
    if not isinstance(result, dict):
        raise ValueError("invalid rate-limit response")
    by_id = result.get("rateLimitsByLimitId")
    bucket = by_id.get("codex") if isinstance(by_id, dict) else None
    if not isinstance(bucket, dict):
        single = result.get("rateLimits")
        bucket = single if isinstance(single, dict) and single.get("limitId", "codex") == "codex" else None
    if not isinstance(bucket, dict):
        report.update(status="sign_in_required", error="Sign in to Codex to read plan limits")
        return report
    for candidate in (bucket.get("primary"), bucket.get("secondary")):
        if not isinstance(candidate, dict):
            continue
        duration = candidate.get("windowDurationMins")
        name = WINDOWS.get(duration) if isinstance(duration, (int, float)) else None
        used = candidate.get("usedPercent")
        reset = candidate.get("resetsAt")
        if (name is None or isinstance(used, bool) or not isinstance(used, (int, float))
                or not math.isfinite(used) or not 0 <= used <= 100 or isinstance(reset, bool)
                or (reset is not None and (not isinstance(reset, (int, float))
                                           or not math.isfinite(reset)))):
            continue
        report["limits"][name] = {"used_percentage": used, "resets_at": reset,
                                  "as_of": now, "expired": reset is not None and reset <= now}
    report.update(available=True, status="ready", error=None)
    return report


def read_limits(command="codex", timeout=TIMEOUT):
    report = blank_report()
    try:
        # shutil.which also finds the codex.cmd that npm installs on Windows, which Popen won't.
        argv = [shutil.which(command) or command] if isinstance(command, str) else list(command)
        # Killing it afterwards can't cost an MCP login, as the headless `claude -p` once did: an
        # app-server that starts no thread starts no MCP server (strace, codex-cli 0.171: it
        # resolved and reached chatgpt.com only).
        proc = subprocess.Popen(argv + ["app-server"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", bufsize=1,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        report.update(status="missing", error="Codex CLI is not installed")
        return report
    except OSError:
        report["error"] = "Cannot start Codex app-server"
        return report

    messages = queue.Queue()

    def reader():
        try:
            for line in proc.stdout:
                messages.put(line)
        finally:
            messages.put(None)

    threading.Thread(target=reader, daemon=True).start()
    deadline = time.monotonic() + timeout

    def send(message):
        proc.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        proc.stdin.flush()

    def receive(expected_id):
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            line = messages.get(timeout=remaining)
            if line is None:
                raise ValueError("app-server closed unexpectedly")
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                raise ValueError("app-server returned malformed JSON") from None
            if isinstance(message, dict) and message.get("id") == expected_id:
                return message

    try:
        send({"method": "initialize", "id": 1, "params": {"clientInfo": {
            "name": "claude_usage_widget", "title": "Claude Usage Widget", "version": "1.0"}}})
        init = receive(1)
        if "error" in init:
            raise ValueError("Codex app-server initialization failed")
        send({"method": "initialized", "params": {}})
        # No params: newer CLIs take {"excludeResetCreditDetails": true} for background polls like
        # this one, but older ones declare the request without params and would likely reject it
        # (not tried on an old CLI). It would only save one backend lookup per read.
        send({"method": "account/rateLimits/read", "id": 2})
        response = receive(2)
        if "error" in response:
            # Never pass server error details through to a widget or log.
            error = response["error"]
            if isinstance(error, dict) and error.get("code") in INVALID_REQUEST:
                report["error"] = "This Codex CLI can't read plan limits: update it"
            else:
                report.update(status="sign_in_required", error="Codex sign-in or plan access required")
            return report
        return parse_limits(response.get("result"), time.time())
    except (TimeoutError, queue.Empty):
        report["error"] = "Codex app-server timed out"
    except (ValueError, BrokenPipeError, OSError) as exc:
        report["error"] = str(exc) if isinstance(exc, ValueError) else "Codex app-server failed"
    finally:
        proc.kill()
        proc.wait()
        # Bytes a failed write left behind would be flushed again, and fail again, on close.
        with contextlib.suppress(OSError):
            proc.stdin.close()
        proc.stdout.close()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=["report"], default="report")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = read_limits(os.environ.get("CODEX_USAGE_CODEX", "codex"))
    if args.json:
        json.dump(report, sys.stdout)
        print()
    else:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
