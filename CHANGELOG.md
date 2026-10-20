# Changelog

The version is the Plasma widget's (`plasmoid/package/metadata.json`). It also covers the
`claude-usage` and `codex-usage` commands and the Windows tray.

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
