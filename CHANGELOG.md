# Changelog

The version is the Plasma widget's (`plasmoid/package/metadata.json`). It also covers the
`claude-usage` and `codex-usage` commands and the Windows tray.

## 0.8.0 (2026-12-24)

Plasma widget only; the commands and the Windows tray are unchanged.

- **A green badge for finished sessions.** While no session needs you, the panel badge turns green
  and counts the sessions that have answered and are ready for your next prompt. A session that
  needs you comes first: the badge is then amber and counts only those. A session that never got
  a prompt, as after `/clear`, doesn't count. The tooltip names the finished sessions too.
- Click a finished session in the popup to mark it seen, like one that needs you. It counts again
  after its next response.
- The setting for the panel badge covers both colors.

## 0.7.0 (2026-11-29)

- **The 5-hour and 7-day limits stay current while only headless sessions run.** The report took
  them from the status line alone, which `claude -p` sessions don't run, so it could keep showing
  an expired reading long after the reset. Claude Code's own `get_usage` answer, asked every 5
  minutes, now counts as one more reading, timed by when Claude Code was asked, and a reading of
  a window that had reset by then gives way to it. `limits.five_hour` and `.seven_day` gain
  `source` (`statusline` or `usage`); `session_id` is `null` for the answer; `version` stays `1`.
- **`claude-usage report --fresh`** asks Claude Code unless it was asked in the last minute, rather
  than 5 minutes: for a script about to start something costly.
- Plasma widget: the popup's footer says the limits also update every 5 minutes.

## 0.6.1 (2026-11-21)

- **The Fable limit no longer vanishes for an hour after a wake-up.** On resume from suspend,
  `claude-usage report` asked at once, and Claude Code answered without any plan limits
  (likely because the network was not up yet). The report took that for an account without
  them and asked again only an hour later. Now an answer without limits after one with them
  counts as a failed refresh: the last reading stays, greyed and marked stale, and the next
  try comes 5 minutes later. Only a second such answer in a row stops the readings.
- **`claude-usage report` no longer logs you out of MCP servers.** Its headless `claude -p` now
  runs with `--strict-mcp-config` and starts no MCP server. Before, each run every 5 minutes
  connected to all of them, and near the expiry of a server's OAuth token it refreshed the token;
  a run that exited right after answering could leave the rotated refresh token unsaved, and the
  server then needed a new login.

## 0.6.0 (2026-11-16)

- **The weekly Fable limit.** `claude-usage report` asks Claude Code itself for the limits of
  single models, as its `/usage` screen shows them: a headless `claude -p` gets one `get_usage`
  control request, at most every 5 minutes. No model is called and no credentials file is read.
  The report gains `limits.fable`, `model_limits[]` and `plan_usage`; `version` stays `1`.
  `report --no-fetch` shows the stored reading. Seen on Claude Code 2.1.325, which marks the
  answer's shape experimental.
- **Plasma widget:** a "Fable · 7 days" row in the popup, with what the limit is of the 7-day
  one (`1 of its 50 weekly points`). Click it to show it in the panel (`Fable · 4d 3h`). A
  failed refresh keeps the last reading, greyed and marked stale. The tooltip has the line too.
- **`claude-usage log on`** appends every reading to `readings.jsonl`: one line per response
  from the status line, one per answer about the per-model limits. Off by default.
- `statusline --print` adds `Fable 2%` while the stored reading is fresh.
- The Windows tray's menu has a "Fable, 7 days" line. Like the rest of the tray, not run.

## 0.5.0 (2026-10-20)

Plasma widget only; the commands and the Windows tray are unchanged.

- **Pick the panel figure in the popup.** Click any plan limit to show it in the panel: Codex 5
  hours or 7 days, Claude Code 5 hours, 7 days or spend. The one shown has an accent
  background. The panel's bottom line names any window but the 5-hour one (`7d · 4d 3h`,
  `Codex 7d · 4d 3h`, `spend`). The "Panel figure" choice is gone from the settings.
- **Three choices for Claude Code in the settings:** off, plan limits only, or plan limits,
  sessions and context. Without sessions, the popup has no session list, the panel no badge,
  and the tooltip no "needs you" lines.
- Settings from 0.4.0 carry over: the panel keeps the service it showed, with its 5-hour
  window, and sessions stay on.

## 0.4.0 (2026-10-03)

- **Codex plan limits**, optional. The new `codex-usage` command reads the signed-in Codex
  account's 5-hour and 7-day limits from the local Codex CLI's app-server and exits. It never
  starts a turn or reads auth files.
- The Plasma widget and the Windows tray can show Claude, Codex or both, choose which one the
  panel or icon shows, and test each one's availability. A failed Codex refresh keeps the last
  reading, greyed and marked stale.
- The popup lists the Codex limits first, then Claude Code's limits and sessions. The panel
  names the service only while Codex is in use; a vertical panel gives the name a line of its
  own.

## 0.3.0 (2026-09-30)

- A background session that was just `/clear`ed reads ready, not blocked, until its first
  prompt. A session ended by `/clear` says "cleared" rather than "closed".
- Click a session that needs you to mark it seen. It stops counting in the panel and the tooltip
  until it needs you again.
- The panel dot became a badge with the count, `9+` beyond nine.

## 0.2.0 (2026-09-30)

- **Session states.** The report asks `claude agents --json` which sessions are open and what
  each one is doing (`live`, `activity`, `waiting_for`, `kind`). A session Claude Code no longer
  lists counts as closed.
- The widget colors each session's context bar by its state: working, needs you, ready or
  closed. It says why a session needs you and shows a dot in the panel while one does.
- A settings page: session states, closed sessions, the panel dot.

## 0.1.0 (2026-09-30)

- **The `claude-usage` command**, a standard-library Python script for Linux, macOS and
  Windows:
  - it runs as Claude Code's status line command and keeps each session's figures in a file;
  - `claude-usage report [--json]` prints them;
  - `configure` / `unconfigure` set it up in `~/.claude/settings.json`, along with a
    `SessionEnd` hook;
  - a memory template lets Claude sessions pace their work by the limits.
- **The KDE Plasma 6 widget:** the 5-hour limit in the panel; in the popup, the plan limits and
  every session's context.
- **A Windows tray icon**, not yet tested on Windows.
