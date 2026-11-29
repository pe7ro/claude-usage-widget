#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
"""Claude Code plan limits and session context, for a terminal, a widget or another session.

Claude Code hands its status line command a JSON snapshot of the session on stdin: the context
window and, for claude.ai Pro/Max logins, the 5-hour and 7-day plan limits. It is the only
documented place those limits appear, and it runs locally without spending tokens. This script
is that status line command: it keeps the newest snapshot of every session on disk, and reports
all of them at once: as text for a terminal or a Claude session, as JSON for a desktop widget
(https://github.com/pe7ro/claude-usage-widget has one for KDE Plasma and one for Windows). The
report also asks `claude agents --json` which sessions are still open and whether each one is
working, waiting for the user, or ready for the next prompt.

  claude_usage.py statusline [--print]  status line command: stdin JSON -> session file
  claude_usage.py session-end           SessionEnd hook: mark the session ended
  claude_usage.py report [--json]       plan limits + every recent session (the default)
  claude_usage.py log [on|off]          keep every limit reading in readings.jsonl (off by default)
  claude_usage.py configure             add the two commands above to ~/.claude/settings.json
  claude_usage.py unconfigure           remove them again

The status line has the 5-hour and 7-day limits only, as of each session's last response. A limit
of one model (the weekly Fable limit) is read by asking Claude Code itself, as its /usage screen
does: `report` sends a headless `claude -p` one `get_usage` control request, at most every five
minutes (`report --fresh`: once a minute), and keeps the answer in plan-usage.json. No model is
called and no credentials file is read. That answer's 5-hour and 7-day figures count as one more
reading beside the status lines', so the report stays current while only headless sessions run.

Standard library only, Python 3.10+, Linux, macOS and Windows. Files live in
$XDG_STATE_HOME/claude-usage/sessions/<session_id>.json, on Windows in
%LOCALAPPDATA%\\claude-usage\\sessions (override with CLAUDE_USAGE_STATE_DIR).
"""

import argparse
import datetime
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RECORD_VERSION = 1

# A session with no API response for this long is shown as idle rather than active.
IDLE_AFTER = 30 * 60
# Sessions listed in the report: ended ones for a while, others while they have been used lately.
LIST_ENDED_FOR = 6 * 3600
LIST_IDLE_FOR = 24 * 3600
# Files are kept longer than they are listed: an old session's reading of the 7-day window is
# still the newest reading there is when nothing ran for days.
KEEP_FILES_FOR = 8 * 86400
# Two readings belong to the same limit window when their resets_at differ by less than this.
SAME_WINDOW = 10 * 60
# Readings of one window taken this close together are compared by value, not by time: parallel
# sessions report in the order their responses end, which need not be the order of the numbers.
CONCURRENT = 5 * 60
# ...unless the newest of them is this many points below the highest: that is a usage reset, not a
# late report. Readings that only arrive out of order differ by what was used in between.
USAGE_RESET_DROP = 20

# `claude agents --json` answers in a fraction of a second; a supervisor that doesn't respond
# must not hold up the widget.
AGENTS_TIMEOUT = 5
# A session that wrote its file this recently may not be in that list yet (it has just started,
# or just /clear'ed into a new id), so its absence doesn't yet mean it was closed.
LISTING_GRACE = 60

LIMIT_WINDOWS = ("five_hour", "seven_day", "spend_limit")

# The per-model limits are asked for at most this often: each time starts a Claude Code process
# (about 1.5 s and 270 MB, measured with 2.1.325), and the widget asks for a report every 30 s.
PLAN_USAGE_EVERY = 5 * 60
# `report --fresh` asks again once the last attempt is this old: for a script about to start
# something costly, which wants a newer figure than PLAN_USAGE_EVERY gives.
PLAN_USAGE_FRESH_EVERY = 60
PLAN_USAGE_TIMEOUT = 20
# An account without plan limits (an API key, a cloud provider) is asked again only this often.
PLAN_USAGE_RETRY_UNAVAILABLE = 3600
# The error kept when an account that had plan limits is answered without them (see
# refresh_plan_usage); a second such answer in a row means the account has none.
PLAN_USAGE_NO_LIMITS = "Claude Code reported no plan limits"
# A reading this old is no longer shown as current by the status line.
PLAN_USAGE_FRESH = 3 * PLAN_USAGE_EVERY
# The model whose limit gets a place of its own in the report (limits.fable).
FABLE = "fable"

SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")

ON_WINDOWS = sys.platform == "win32"


# --- files -------------------------------------------------------------------------------------

def state_dir() -> Path:
    override = os.environ.get("CLAUDE_USAGE_STATE_DIR")
    if override:
        return Path(override)
    if ON_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
    else:
        base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "claude-usage"


def sessions_dir() -> Path:
    return state_dir() / "sessions"


def session_path(session_id: str) -> Path:
    return sessions_dir() / f"{session_id}.json"


def safe_session_id(value) -> str | None:
    """The session id becomes a file name, so anything but a plain token is refused."""
    if isinstance(value, str) and SESSION_ID.fullmatch(value):
        return value
    return None


def read_json(path: Path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json_atomic(path: Path, obj, indent=None, mode=None) -> None:
    """Readers never see a half-written file: write a temp file beside it, then rename.

    The file is 0600 unless `mode` says otherwise (settings.json keeps the mode it had).
    """
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        if mode is not None and hasattr(os, "fchmod"):  # Windows has it only from Python 3.13
            os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=indent, ensure_ascii=False)
            if indent is not None:
                f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def plan_usage_path() -> Path:
    return state_dir() / "plan-usage.json"


def config_path() -> Path:
    return state_dir() / "config.json"


def log_path() -> Path:
    return state_dir() / "readings.jsonl"


def logging_enabled() -> bool:
    return as_dict(read_json(config_path())).get("log") is True


def append_reading(entry: dict) -> None:
    """One line per reading, never rewritten and never pruned: the history the session files
    don't keep. A line is one short write to a file opened for appending, so parallel sessions
    don't mix theirs."""
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = json.dumps(entry, separators=(",", ":")) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def load_records() -> dict[str, dict]:
    records = {}
    try:
        paths = list(sessions_dir().glob("*.json"))
    except OSError:
        return records
    for path in paths:
        if path.name.startswith("."):
            continue
        rec = read_json(path)
        if isinstance(rec, dict) and isinstance(rec.get("status"), dict):
            records[path.stem] = rec
    return records


# --- values ------------------------------------------------------------------------------------

def num(value) -> float | None:
    """A JSON number, or None. The status line's numbers can be null early in a session."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def response_fingerprint(status: dict) -> list:
    """Changes when the snapshot reflects a new API response.

    The status line also re-runs without one (a prompt cache expiring, a limit window resetting),
    so the time a file was written is not the time its numbers were measured.
    """
    cost = as_dict(status.get("cost"))
    ctx = as_dict(status.get("context_window"))
    return [
        cost.get("total_api_duration_ms"),
        ctx.get("total_input_tokens"),
        ctx.get("total_output_tokens"),
        status.get("prompt_id"),
    ]


def transcript_mtime(status: dict) -> float | None:
    """When the session last wrote its transcript. Only the file's time is read, never its
    contents: the transcript format is internal to Claude Code."""
    path = status.get("transcript_path")
    if not isinstance(path, str) or not path:
        return None
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def context_view(ctx: dict) -> dict:
    size = num(ctx.get("context_window_size"))
    used = num(ctx.get("used_percentage"))
    remaining = num(ctx.get("remaining_percentage"))
    if used is None and remaining is not None:
        used = 100.0 - remaining
    if used is None and size:
        usage = as_dict(ctx.get("current_usage"))
        parts = [num(usage.get(k)) for k in
                 ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
        if any(p is not None for p in parts):
            used = sum(p or 0.0 for p in parts) / size * 100.0
    if remaining is None and used is not None:
        remaining = 100.0 - used
    return {
        "size": size,
        "used_percentage": used,
        "remaining_percentage": remaining,
        "free_tokens": size * remaining / 100.0 if size and remaining is not None else None,
    }


# --- writing -----------------------------------------------------------------------------------

def record_status(status: dict, now: float) -> Path | None:
    """Store one status line snapshot as the newest state of its session."""
    session_id = safe_session_id(status.get("session_id"))
    if session_id is None:
        return None
    path = session_path(session_id)
    old = read_json(path)
    old = old if isinstance(old, dict) else {}

    fingerprint = response_fingerprint(status)
    response_at = old.get("response_at")
    if not isinstance(response_at, (int, float)):
        # First sight of a session that may have been idle for hours (every open session runs
        # its status line when the command is first configured): its transcript knows better.
        response_at = min(now, transcript_mtime(status) or now)
    elif old.get("fingerprint") != fingerprint:
        response_at = now

    # Claude Code drops a window from the JSON once its resets_at passes. The last reading of it
    # is kept, so the widget can say "reset at 16:40" instead of "no data".
    limits = {name: w for name, w in as_dict(old.get("limits")).items()
              if isinstance(w, dict) and (num(w.get("resets_at")) or now) > now - KEEP_FILES_FOR}
    for name, window in as_dict(status.get("rate_limits")).items():
        window = as_dict(window)
        used = num(window.get("used_percentage"))
        if used is not None:
            limits[name] = {
                "used_percentage": used,
                "resets_at": num(window.get("resets_at")),
                "seen_at": response_at,
            }

    write_json_atomic(path, {
        "version": RECORD_VERSION,
        "written_at": now,
        "response_at": response_at,
        "fingerprint": fingerprint,
        "limits": limits,
        "status": status,
    })
    # Only a new response is a reading. The status line also re-runs without one, and then an
    # idle session repeats the figures of its last response: after a usage reset that is the
    # figure from before it (seen: 89 % logged as new beside the account's 40 %).
    if old.get("fingerprint") != fingerprint and logging_enabled():
        append_reading(status_reading(status, session_id, response_at))
    return path


def status_reading(status: dict, session_id: str, now: float) -> dict:
    """What the log keeps of a status line snapshot: the limits and what was running. No paths,
    no session name."""
    windows = {}
    for name, window in as_dict(status.get("rate_limits")).items():
        used = num(as_dict(window).get("used_percentage"))
        if used is not None:
            windows[name] = {"used_percentage": used, "resets_at": num(as_dict(window).get("resets_at"))}
    ctx = as_dict(status.get("context_window"))
    return {
        "t": round(now, 3),
        "source": "statusline",
        "session": session_id,
        "model": as_dict(status.get("model")).get("id"),
        "effort": as_dict(status.get("effort")).get("level"),
        "cost_usd": num(as_dict(status.get("cost")).get("total_cost_usd")),
        "input_tokens": num(ctx.get("total_input_tokens")),
        "output_tokens": num(ctx.get("total_output_tokens")),
        "limits": windows,
    }


def mark_ended(hook: dict, now: float) -> Path | None:
    session_id = safe_session_id(hook.get("session_id"))
    if session_id is None:
        return None
    path = session_path(session_id)
    rec = read_json(path)
    if not isinstance(rec, dict):
        return None  # no status line ever ran for it, so there is nothing to show as ended
    rec["ended_at"] = now
    rec["end_reason"] = hook.get("reason")
    write_json_atomic(path, rec)
    return path


# --- open sessions -----------------------------------------------------------------------------

def claude_command() -> str | None:
    override = os.environ.get("CLAUDE_USAGE_CLAUDE")
    if override:
        return override
    found = shutil.which("claude")
    if found:
        return found
    # Where the native installer puts it: a widget's PATH may not include it.
    installed = Path.home() / ".local" / "bin" / ("claude.exe" if ON_WINDOWS else "claude")
    return str(installed) if installed.exists() else None


def fetch_agents() -> tuple[list | None, str | None]:
    """Claude Code's list of open sessions, or why there is none. Never raises: without the list
    the report falls back to judging sessions by the time of their last response.

    `claude agents --json` is documented as the supported way to read session state from outside
    Claude Code. It lists every session whose process is alive, and background sessions that are
    still working or blocked even when theirs has exited. (`--all` would add every finished
    background session, however old: the supervisor stops their processes after about an hour
    unattached, and from then on they count as closed here.)
    """
    command = claude_command()
    if command is None:
        return None, "the claude command was not found"
    try:
        done = subprocess.run([command, "agents", "--json"], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=AGENTS_TIMEOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return None, f"claude agents --json gave no answer within {AGENTS_TIMEOUT} s"
    except OSError as e:
        return None, f"can't run {command}: {e.strerror or e}"
    if done.returncode != 0:
        # e.g. "'claude agents --json' is disabled by CLAUDE_CODE_DISABLE_AGENT_VIEW."
        said = (done.stderr or done.stdout).decode("utf-8", "replace").strip().splitlines()
        return None, (said[0][:200] if said else f"claude agents --json exited with {done.returncode}")
    try:
        entries = json.loads(done.stdout)
    except ValueError:
        entries = None
    if not isinstance(entries, list):
        return None, "claude agents --json printed something other than a list"
    return [e for e in entries if isinstance(e, dict)], None


NOT_LISTED = {"live": None, "activity": None, "waiting_for": None, "kind": None}


def agent_view(entry: dict) -> dict:
    """What one `claude agents --json` entry says about its session: whether it is still open,
    and whether it is working, needs the user, or is ready for the next prompt."""
    status = entry.get("status")  # busy | waiting | idle, while the process is alive
    state = entry.get("state")    # working | blocked | done | failed | stopped, background only
    kind = entry.get("kind")
    waiting_for = entry.get("waitingFor") if isinstance(entry.get("waitingFor"), str) else None
    if kind == "background" and state is not None:
        live = state != "stopped"  # listed without a process only while working or blocked
    else:
        live = isinstance(entry.get("pid"), int)
    activity = None
    if live:
        if status == "waiting" or state in ("blocked", "failed"):
            activity = "needs_input"
            if state == "failed" and waiting_for is None:
                waiting_for = "failed"
        elif status == "busy" or state == "working":
            # A background session between steps it drives itself (a /loop, a wait on CI) is
            # working too, though its process is idle meanwhile.
            activity = "working"
        elif status == "idle" or state == "done":
            activity = "ready"
    return {
        "live": live,
        "activity": activity,
        "waiting_for": waiting_for if activity == "needs_input" else None,
        "kind": kind if isinstance(kind, str) else None,
    }


def had_prompt(status: dict) -> bool:
    """Whether the session has had a prompt yet. A fresh one, e.g. just after /clear, hasn't."""
    return bool(status.get("prompt_id")) \
        or (num(as_dict(status.get("cost")).get("total_api_duration_ms")) or 0) > 0 \
        or (num(as_dict(status.get("context_window")).get("total_input_tokens")) or 0) > 0


def agents_by_session(entries: list) -> dict[str, dict]:
    """agent_view per session id. Should an id be listed twice, the open entry wins, then the
    one started last."""
    best = {}
    for entry in entries:
        session_id = entry.get("sessionId")
        if not isinstance(session_id, str):
            continue
        view = agent_view(entry)
        rank = (view["live"], num(entry.get("startedAt")) or 0.0)
        if session_id not in best or rank > best[session_id][0]:
            best[session_id] = (rank, view)
    return {session_id: view for session_id, (_, view) in best.items()}


# --- reading -----------------------------------------------------------------------------------

def usage_reading(name: str, stored: dict) -> tuple | None:
    """Claude Code's answer about one window as a reading: no session, timed by when it was asked."""
    fetched = num(stored.get("fetched_at"))
    window = as_dict(as_dict(stored.get("windows")).get(name))
    used = num(window.get("used_percentage"))
    if fetched is None or used is None:
        return None
    return None, used, num(window.get("resets_at")), fetched


def best_limit(name: str, records: dict[str, dict], now: float, stored: dict | None = None) -> dict | None:
    """The current reading of one limit window across all sessions and Claude Code's own answer.

    Every session sees the same account-wide limit, each as of its own last response. The newest
    window is the one with the latest resets_at. Within one window usage normally only goes up,
    but a usage reset brings it back down and keeps resets_at, so the newest reading wins; of
    readings taken within CONCURRENT of it, the highest. Unless the newest is USAGE_RESET_DROP
    below that highest: then it is a reset, and wins. (A smaller reset shows up once the higher
    reading is CONCURRENT old; a late report that far below the rest would show until the next.)

    The answer to `get_usage` (`stored`, see refresh_plan_usage) is one more reading, timed by when
    Claude Code was asked. Headless sessions run no status line, so while only they run it is the
    only new reading there is. It knows the account as of that time: a status line reading of a
    window that had reset by then is out of date, even when the answer names no window at all
    (`resets_at` null: none is open).
    """
    readings = []
    for session_id, rec in records.items():
        window = as_dict(as_dict(rec.get("limits")).get(name))
        used = num(window.get("used_percentage"))
        if used is not None:
            readings.append((session_id, used, num(window.get("resets_at")),
                             num(window.get("seen_at")) or 0.0))
    asked = usage_reading(name, as_dict(stored))
    if asked is not None:
        readings = [r for r in readings if r[2] is None or r[2] > asked[3]] + [asked]
    if not readings:
        return None
    newest_reset = max(r[2] or 0.0 for r in readings)
    same_window = [r for r in readings if (r[2] or 0.0) >= newest_reset - SAME_WINDOW]
    newest_seen = max(r[3] for r in same_window)
    recent = [r for r in same_window if r[3] >= newest_seen - CONCURRENT]
    highest = max(recent, key=lambda r: (r[1], r[3]))
    newest = max(recent, key=lambda r: (r[3], r[1]))
    pick = newest if newest[1] <= highest[1] - USAGE_RESET_DROP else highest
    session_id, used, resets_at, seen_at = pick
    return {
        "used_percentage": used,
        "resets_at": resets_at,
        "as_of": seen_at,
        "expired": resets_at is not None and resets_at <= now,
        "session_id": session_id,
        "source": "statusline" if session_id is not None else "usage",
    }


def display_path(path: str) -> str:
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def session_view(session_id: str, rec: dict, now: float, agents: dict[str, dict] | None = None) -> dict:
    """One session for the report. `agents` is agents_by_session() of Claude Code's list of open
    sessions, or None when there is no list: then only the time of the last response tells."""
    status = rec["status"]
    workspace = as_dict(status.get("workspace"))
    model = as_dict(status.get("model"))
    project_dir = workspace.get("project_dir") or status.get("cwd") or ""
    cwd = workspace.get("current_dir") or status.get("cwd") or project_dir
    last = num(rec.get("response_at")) or num(rec.get("written_at")) or 0.0
    ended_at = num(rec.get("ended_at"))
    agent = NOT_LISTED
    if ended_at is not None:
        agent = dict(NOT_LISTED, live=False if agents is not None else None)
    elif agents is not None:
        agent = agents.get(session_id) or NOT_LISTED
        written = num(rec.get("written_at")) or 0.0
        if agent is NOT_LISTED and now - written > LISTING_GRACE:
            agent = dict(NOT_LISTED, live=False)  # closed without a SessionEnd, e.g. its terminal
        elif agent["activity"] == "needs_input" and agent["waiting_for"] is None and not had_prompt(status):
            # A background session "blocked" on its first prompt, as it is after /clear, is ready
            # for it. An open prompt (waiting_for) needs you even in a fresh session.
            agent = dict(agent, activity="ready")
    if ended_at is not None or agent["live"] is False:
        state = "ended"
    elif now - last > IDLE_AFTER:
        state = "idle"
    else:
        state = "active"
    return {
        "session_id": session_id,
        "title": status.get("session_name") or (Path(project_dir).name if project_dir else session_id[:8]),
        "project_dir": project_dir,
        "cwd": cwd,
        "cwd_display": display_path(cwd),
        "model": model.get("display_name") or model.get("id"),
        "model_short": re.sub(r"\s*\(.*\)$", "", model.get("display_name") or model.get("id") or ""),
        "context": context_view(as_dict(status.get("context_window"))),
        "cost_usd": num(as_dict(status.get("cost")).get("total_cost_usd")),
        "last_response_at": last,
        "ended_at": ended_at,
        "end_reason": rec.get("end_reason"),
        "state": state,
        "live": agent["live"],
        "activity": agent["activity"],
        "waiting_for": agent["waiting_for"],
        "kind": agent["kind"],
        "claude_version": status.get("version"),
    }


# --- per-model limits --------------------------------------------------------------------------

def iso_time(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.timestamp()


def percent_window(window) -> dict | None:
    used = num(as_dict(window).get("utilization"))
    if used is None:
        return None
    # The answer's reset times are a fraction of a second short of the full minute (12:59:59.67).
    resets_at = iso_time(as_dict(window).get("resets_at"))
    return {"used_percentage": used, "resets_at": None if resets_at is None else float(round(resets_at))}


def parse_plan_usage(response) -> dict:
    """The limits in the answer to a `get_usage` control request (Claude Code marks its shape
    experimental, so every part is optional here).

    `rate_limits.model_scoped` lists the weekly limits of single models: a label, a percentage and
    a reset time. The raw `limits` array beside it says in `weekly_scoped_shares` how such a limit
    relates to the weekly one: how many of the week's points it may use and has used.
    """
    rate = as_dict(response).get("rate_limits")
    if not isinstance(rate, dict):
        return {"available": False, "windows": {}, "models": []}
    windows = {}
    for name in ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet"):
        window = percent_window(rate.get(name))
        if window is not None:
            windows[name] = window

    shares = {}
    raw = rate.get("limits") if isinstance(rate.get("limits"), list) else []
    for share in rate.get("weekly_scoped_shares") if isinstance(rate.get("weekly_scoped_shares"), list) else []:
        share = as_dict(share)
        index = share.get("limit_index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(raw):
            continue
        label = as_dict(as_dict(as_dict(raw[index]).get("scope")).get("model")).get("display_name")
        if isinstance(label, str):
            shares[label] = (num(share.get("used_percent_of_weekly")),
                             num(share.get("allowance_percent_of_weekly")))

    models = []
    for entry in rate.get("model_scoped") if isinstance(rate.get("model_scoped"), list) else []:
        entry = as_dict(entry)
        label = entry.get("display_name")
        window = percent_window(entry)
        if not isinstance(label, str) or not label or window is None:
            continue
        used_of_week, allowance_of_week = shares.get(label, (None, None))
        models.append({"display_name": label[:40], **window,
                       "weekly_used": used_of_week, "weekly_allowance": allowance_of_week})
    return {"available": True, "windows": windows, "models": models}


def fetch_plan_usage() -> tuple[dict | None, str | None]:
    """Ask Claude Code for the account's limits, or say why there is no answer. Never raises.

    A headless `claude -p` reads one control request from stdin, answers it and exits when stdin
    closes. `skip_behaviors` leaves out its scan of the week's transcripts; nothing is sent to a
    model, and `--no-session-persistence` keeps the run from leaving a transcript.

    `--strict-mcp-config` with no `--mcp-config` starts no MCP server. Without it every run
    connects to all of them and, near an OAuth token's expiry, refreshes it; the run exits as soon
    as it has answered, sometimes after the server rotated the refresh token and before the new one
    was saved, which loses that server's login (seen with GitLab, whose tokens last two hours).
    """
    command = claude_command()
    if command is None:
        return None, "the claude command was not found"
    request = {"type": "control_request", "request_id": "claude-usage",
               "request": {"subtype": "get_usage", "skip_behaviors": True}}
    try:
        cwd = state_dir()
        cwd.mkdir(parents=True, exist_ok=True, mode=0o700)
        done = subprocess.run(
            [command, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
             "--verbose", "--no-session-persistence", "--strict-mcp-config"],
            input=(json.dumps(request) + "\n").encode("utf-8"), capture_output=True,
            timeout=PLAN_USAGE_TIMEOUT, cwd=cwd,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return None, f"claude gave no usage answer within {PLAN_USAGE_TIMEOUT} s"
    except OSError as e:
        return None, f"can't run {command}: {e.strerror or e}"
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            continue
        answer = as_dict(as_dict(message).get("response"))
        if as_dict(message).get("type") != "control_response" or answer.get("request_id") != "claude-usage":
            continue
        if answer.get("subtype") != "success":
            # An older Claude Code doesn't know the request. Its error text stays out of the report.
            return None, "this Claude Code can't report plan usage: update it"
        return parse_plan_usage(answer.get("response")), None
    return None, "claude answered nothing to the usage request"


def refresh_plan_usage(now: float, fetch=fetch_plan_usage, every: float | None = None) -> dict:
    """The stored plan limits, asked for again when they are PLAN_USAGE_EVERY old (`every`, when
    given: `report --fresh` asks once the last attempt is PLAN_USAGE_FRESH_EVERY old, even for an
    account without plan limits).

    The attempt is written down before asking, so a second report started meanwhile doesn't ask
    too. A failed attempt keeps the last answer and its time, with the error beside it.

    An answer without plan limits right after one with them counts as a failed attempt too. Claude
    Code gave that answer in the same second the machine woke from suspend, likely before the
    network was up; stored as is, it hid the limits for PLAN_USAGE_RETRY_UNAVAILABLE. Only a
    second such answer in a row says the account no longer has plan limits.
    """
    path = plan_usage_path()
    stored = as_dict(read_json(path))
    attempted = num(stored.get("attempted_at")) or 0.0
    wait = PLAN_USAGE_RETRY_UNAVAILABLE if stored.get("available") is False else PLAN_USAGE_EVERY
    wait = wait if every is None else every
    if 0 <= now - attempted < wait:
        return stored
    stored = {"version": RECORD_VERSION, "fetched_at": None, "available": None, "windows": {},
              "models": [], **stored, "attempted_at": now}
    try:
        write_json_atomic(path, stored)
    except OSError:
        return stored
    usage, error = fetch()
    if (usage is not None and not usage["available"] and stored.get("available") is True
            and stored.get("error") != PLAN_USAGE_NO_LIMITS):
        usage, error = None, PLAN_USAGE_NO_LIMITS
    if usage is None:
        stored["error"] = error
    else:
        stored.update(usage, fetched_at=now, error=None)
        if usage["available"] and logging_enabled():
            try:
                append_reading({"t": round(now, 3), "source": "usage",
                                "limits": usage["windows"], "models": usage["models"]})
            except OSError:
                pass
    try:
        write_json_atomic(path, stored)
    except OSError:
        pass
    return stored


def model_limits(stored: dict, now: float) -> list[dict]:
    """The stored per-model limits in the report's form."""
    fetched = num(stored.get("fetched_at"))
    models = stored.get("models")
    if fetched is None or not isinstance(models, list):
        return []
    result = []
    for entry in models:
        entry = as_dict(entry)
        used = num(entry.get("used_percentage"))
        if used is None or not isinstance(entry.get("display_name"), str):
            continue
        resets_at = num(entry.get("resets_at"))
        result.append({
            "display_name": entry["display_name"],
            "used_percentage": used,
            "resets_at": resets_at,
            "as_of": fetched,
            "expired": resets_at is not None and resets_at <= now,
            # The last attempt failed: the figure is the one from as_of.
            "stale": bool(stored.get("error")),
            "weekly_used": num(entry.get("weekly_used")),
            "weekly_allowance": num(entry.get("weekly_allowance")),
            "source": "usage",
        })
    return result


def prune(records: dict[str, dict], now: float) -> None:
    for session_id, rec in list(records.items()):
        written = num(rec.get("written_at")) or 0.0
        if now - written > KEEP_FILES_FOR:
            try:
                session_path(session_id).unlink()
            except OSError:
                pass
            del records[session_id]


def build_report(now: float | None = None, listing=None, usage=None) -> dict:
    """`listing` returns Claude Code's list of open sessions like fetch_agents(). It is asked only
    after the session files are read, so a session found in them is in the list if still open.
    `usage` returns the stored per-model limits like refresh_plan_usage(); without it the report
    shows what is stored and asks nothing."""
    now = time.time() if now is None else now
    stored = usage(now) if usage is not None else as_dict(read_json(plan_usage_path()))
    models = model_limits(stored, now)
    records = load_records()
    prune(records, now)
    entries, live_error = listing() if listing is not None else (None, None)
    agents = agents_by_session(entries) if entries is not None else None

    sessions = []
    for session_id, rec in records.items():
        view = session_view(session_id, rec, now, agents)
        if view["state"] == "ended":
            since = view["ended_at"] if view["ended_at"] is not None else view["last_response_at"]
            if now - since > LIST_ENDED_FOR:
                continue
        elif not view["live"] and now - view["last_response_at"] > LIST_IDLE_FOR:
            continue  # an open session stays listed however long ago it last answered
        sessions.append(view)
    order = {"active": 0, "idle": 1, "ended": 2}
    sessions.sort(key=lambda s: (s["activity"] != "needs_input", order[s["state"]], -s["last_response_at"]))

    return {
        "version": RECORD_VERSION,
        "generated_at": now,
        "limits": {**{name: best_limit(name, records, now, stored) for name in LIMIT_WINDOWS},
                   FABLE: next((m for m in models if m["display_name"].lower() == FABLE), None)},
        "model_limits": models,
        "plan_usage": {"available": stored.get("available"), "error": stored.get("error") or None},
        "live": {"available": entries is not None, "error": live_error},
        "sessions": sessions,
    }


# --- text --------------------------------------------------------------------------------------

def fmt_tokens(n: float | None) -> str:
    if n is None:
        return "?"
    if n >= 1_000_000:
        m = n / 1_000_000
        return f"{m:.0f}M" if m >= 10 or abs(m - round(m)) < 0.05 else f"{m:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return f"{n:.0f}"


def fmt_duration(seconds: float) -> str:
    s = max(0, int(seconds))
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m"
    return "<1m"


def fmt_when(ts: float | None, now: float) -> str:
    if ts is None:
        return "?"
    t = time.localtime(ts)
    if time.strftime("%Y-%m-%d", t) == time.strftime("%Y-%m-%d", time.localtime(now)):
        return time.strftime("%H:%M", t)
    return time.strftime("%a %H:%M", t)


def limit_text(limit: dict | None, now: float) -> str:
    if limit is None:
        return "no reading yet"
    if limit["expired"]:
        return f"reset at {fmt_when(limit['resets_at'], now)}, no reading since"
    text = f"{limit['used_percentage']:.0f}%"
    if limit["resets_at"] is not None:
        text += (f"  resets {fmt_when(limit['resets_at'], now)}"
                 f" (in {fmt_duration(limit['resets_at'] - now)})")
    return text + f"  as of {fmt_when(limit['as_of'], now)}"


def session_state_text(s: dict, now: float) -> str:
    if s["state"] == "ended":
        word = "cleared" if s["end_reason"] == "clear" else "closed"
        return f"{word} {fmt_duration(now - s['ended_at'])} ago" if s["ended_at"] is not None else word
    if s["activity"] == "working":
        return "working"
    if s["activity"] == "needs_input":
        return f"needs you ({s['waiting_for']})" if s["waiting_for"] else "needs you"
    word = "ready" if s["activity"] == "ready" else s["state"]
    return f"{word} {fmt_duration(now - s['last_response_at'])} ago"


def report_text(report: dict) -> str:
    now = report["generated_at"]
    limits = report["limits"]
    lines = [f"5-hour   {limit_text(limits['five_hour'], now)}",
             f"7-day    {limit_text(limits['seven_day'], now)}"]
    if limits.get("spend_limit"):
        lines.append(f"spend    {limit_text(limits['spend_limit'], now)}")
    for m in report.get("model_limits") or []:
        text = f"{m['display_name'][:8]:<8} {limit_text(m, now)}"
        if not m["expired"] and m["weekly_used"] is not None and m["weekly_allowance"] is not None:
            text += f"  ({m['weekly_used']:.0f} of its {m['weekly_allowance']:.0f} points of the 7-day limit)"
        lines.append(text + ("  (stale)" if m["stale"] else ""))
    if as_dict(report.get("plan_usage")).get("error"):
        lines.append(f"per-model limits unavailable: {report['plan_usage']['error']}")
    lines.append("")
    if not report["sessions"]:
        lines.append("no Claude Code session seen in the last 24 hours")
    for s in report["sessions"]:
        ctx = s["context"]
        if ctx["free_tokens"] is not None:
            context = (f"{fmt_tokens(ctx['free_tokens'])} free of {fmt_tokens(ctx['size'])}"
                       f" ({ctx['remaining_percentage']:.0f}%)")
        else:
            context = "context not measured yet"
        title = s["title"] if len(s["title"]) <= 28 else s["title"][:27] + "…"
        lines.append(f"{title:<28} {s['model_short'] or '?':<10} {context:<26}"
                     f" {session_state_text(s, now)}   {s['cwd_display']}")
    live = report.get("live") or {}
    if live.get("error"):
        lines.append(f"session states unavailable: {live['error']}")
    return "\n".join(lines)


def status_line_text(status: dict, now: float) -> str:
    parts = []
    ctx = context_view(as_dict(status.get("context_window")))
    if ctx["free_tokens"] is not None:
        parts.append(f"ctx {fmt_tokens(ctx['free_tokens'])} free ({ctx['remaining_percentage']:.0f}%)")
    limits = as_dict(status.get("rate_limits"))
    five = as_dict(limits.get("five_hour"))
    if num(five.get("used_percentage")) is not None:
        text = f"5h {num(five['used_percentage']):.0f}%"
        if num(five.get("resets_at")) is not None:
            text += f" → {fmt_when(num(five['resets_at']), now)}"
        parts.append(text)
    seven = as_dict(limits.get("seven_day"))
    if num(seven.get("used_percentage")) is not None:
        parts.append(f"7d {num(seven['used_percentage']):.0f}%")
    # The per-model limits are not in the status line's JSON: the last ones `report` stored.
    for m in model_limits(as_dict(read_json(plan_usage_path())), now):
        if not m["expired"] and now - m["as_of"] < PLAN_USAGE_FRESH:
            parts.append(f"{m['display_name']} {m['used_percentage']:.0f}%")
    return " · ".join(parts)


# --- Claude Code settings ----------------------------------------------------------------------

def claude_settings_path() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return Path(base) / "settings.json"


def default_command() -> str:
    """What settings.json should run: the ~/.local/bin/claude-usage install.sh makes, if it's there.

    On Windows Claude Code runs the command through Git Bash, or PowerShell where Git Bash is
    missing. A backslash is an escape in the one and a quoted first word is not a command in the
    other, so the launcher stays bare and only the path is quoted, with forward slashes.
    """
    if ON_WINDOWS:
        launcher = "py" if shutil.which("py") else "python"
        return f'{launcher} "{Path(__file__).resolve().as_posix()}"'
    installed = Path.home() / ".local" / "bin" / "claude-usage"
    if installed.exists():
        return shlex.quote(str(installed))  # a home folder may have a space in its name
    return f"python3 {shlex.quote(str(Path(__file__).resolve()))}"


def is_ours(command, subcommand: str) -> bool:
    return isinstance(command, str) and re.search(
        rf"claude[-_]usage(\.py)?['\"]?\s+{subcommand}\b", command) is not None


def without_our_hook(groups: list) -> list:
    """The SessionEnd groups with our hook taken out. Only a group left with no hooks goes: other
    tools' hooks may share a group with ours."""
    kept = []
    for group in groups:
        hooks = as_dict(group).get("hooks")
        if not isinstance(hooks, list):
            kept.append(group)
            continue
        others = [h for h in hooks if not is_ours(as_dict(h).get("command"), "session-end")]
        if len(others) == len(hooks):
            kept.append(group)
        elif others:
            kept.append({**group, "hooks": others})
    return kept


def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    backup = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(path, backup)
    return backup


def _mode(path: Path) -> int:
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return 0o644


def _load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object")
    return data


def configure(command: str | None = None) -> int:
    path = claude_settings_path()
    command = command or default_command()
    data = _load_settings(path)
    before = json.dumps(data, sort_keys=True)

    current = data.get("statusLine")
    if current and not is_ours(as_dict(current).get("command"), "statusline"):
        print(f"{path} already has a statusLine that isn't ours, leaving it alone:\n"
              f"  {json.dumps(current)}\n"
              f"Remove it (or chain it) and run configure again.", file=sys.stderr)
        return 1
    data["statusLine"] = {"type": "command", "command": f"{command} statusline"}

    hooks = data.setdefault("hooks", {})
    groups = hooks.setdefault("SessionEnd", [])
    groups[:] = without_our_hook(groups)
    groups.append({"matcher": "", "hooks": [{"type": "command", "command": f"{command} session-end"}]})

    if json.dumps(data, sort_keys=True) == before:
        print(f"{path} already configured")
        return 0
    backup = _backup(path)
    write_json_atomic(path, data, indent=2, mode=_mode(path))
    print(f"configured {path}" + (f" (backup: {backup.name})" if backup else ""))
    return 0


def unconfigure() -> int:
    path = claude_settings_path()
    data = _load_settings(path)
    changed = False
    if is_ours(as_dict(data.get("statusLine")).get("command"), "statusline"):
        del data["statusLine"]
        changed = True
    hooks = as_dict(data.get("hooks"))
    groups = hooks.get("SessionEnd")
    if isinstance(groups, list):
        kept = without_our_hook(groups)
        if kept != groups:
            changed = True
            if kept:
                hooks["SessionEnd"] = kept
            else:
                del hooks["SessionEnd"]
                if not hooks:
                    del data["hooks"]
    if not changed:
        print(f"nothing of ours in {path}")
        return 0
    backup = _backup(path)
    write_json_atomic(path, data, indent=2, mode=_mode(path))
    print(f"removed from {path} (backup: {backup.name})")
    return 0


# --- entry points ------------------------------------------------------------------------------

def read_stdin_json():
    # Claude Code sends UTF-8. As bytes, json decodes it whatever the locale's encoding is
    # (on Windows often cp1252).
    return json.load(sys.stdin.buffer)


def cmd_statusline(args) -> int:
    # Runs inside Claude Code after every response: it must never fail or print an error there.
    try:
        status = read_stdin_json()
        if isinstance(status, dict):
            now = time.time()
            record_status(status, now)
            if args.print:
                print(status_line_text(status, now))
    except Exception:
        pass
    return 0


def cmd_session_end(args) -> int:
    try:
        hook = read_stdin_json()
        if isinstance(hook, dict):
            mark_ended(hook, time.time())
    except Exception:
        pass
    return 0


def cmd_log(args) -> int:
    if args.state is not None:
        write_json_atomic(config_path(), {**as_dict(read_json(config_path())), "log": args.state == "on"},
                          indent=2)
    print(f"logging is {'on' if logging_enabled() else 'off'}: {log_path()}")
    return 0


def cmd_report(args) -> int:
    if args.no_fetch:
        usage = None
    elif args.fresh:
        usage = lambda now: refresh_plan_usage(now, every=PLAN_USAGE_FRESH_EVERY)
    else:
        usage = refresh_plan_usage
    report = build_report(listing=fetch_agents, usage=usage)
    if args.json:
        json.dump(report, sys.stdout)  # ASCII: readable whatever encoding the reader assumes
        sys.stdout.write("\n")
    else:
        print(report_text(report))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="claude-usage", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("statusline", help="Claude Code status line command (reads JSON on stdin)")
    p.add_argument("--print", action="store_true", help="also print a status line in the terminal")
    p.set_defaults(func=cmd_statusline)
    sub.add_parser("session-end", help="Claude Code SessionEnd hook").set_defaults(func=cmd_session_end)
    p = sub.add_parser("report", help="plan limits and recent sessions")
    p.add_argument("--json", action="store_true", help="machine-readable, for widgets and scripts")
    fetching = p.add_mutually_exclusive_group()
    fetching.add_argument("--no-fetch", action="store_true",
                          help="don't ask Claude Code for its plan limits; show the stored ones")
    fetching.add_argument("--fresh", action="store_true",
                          help="ask Claude Code unless it was asked in the last minute, not 5 minutes")
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("log", help="keep every limit reading in readings.jsonl; without a word, say whether")
    p.add_argument("state", nargs="?", choices=("on", "off"))
    p.set_defaults(func=cmd_log)
    p = sub.add_parser("configure", help="add the status line and hook to Claude Code settings")
    p.add_argument("--command", help="how settings.json should invoke this script")
    p.set_defaults(func=lambda a: configure(a.command))
    sub.add_parser("unconfigure", help="remove them again").set_defaults(func=lambda a: unconfigure())

    # A pipe on Windows gets the locale's encoding, which has no "→" or "…".
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    args = parser.parse_args(argv)
    if args.cmd is None:
        args = parser.parse_args(["report"])
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
