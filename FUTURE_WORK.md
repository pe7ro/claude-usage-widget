# Future work

Open ideas and known gaps, roughly in order of how much they matter.

## Check Codex widgets on desktops

Check the Codex parts on real desktops: the popup and the panel on Plasma 6 (a vertical panel
too), and the tray icon and menu on Windows, where only `-Print` has run. On Windows, also check
that the helper finds an npm-installed `codex.cmd`.
Also never seen: what the app-server answers a signed-out account. The helper assumes an error,
and reads any error but an unknown method as "sign-in required".

## Per-model limits

- **The `get_usage` answer is experimental** (Claude Code's own word). Only the answer of 2.1.325
  for a Team account with a Fable limit has been seen: `model_scoped`, `weekly_scoped_shares`
  and the `limits` array. Never seen: an account with `seven_day_opus` or `seven_day_sonnet`
  (parsed and logged, shown nowhere), one with two per-model limits, an account without plan
  limits (the code expects `rate_limits: null`, believes it after two such answers in a row and
  then asks only hourly), and what an older Claude Code answers the request (the code expects a
  `control_response` with an error).
- **The widget's rows for other models than Fable** (a `Repeater` over `model_limits`) have
  never had data, and can't be picked for the panel.
- **The Windows tray** shows the Fable line in the menu only; the `-Print` tests don't cover it.
- **The Plasma row has only been rendered offscreen** (`FullView.qml` in a PySide6 `QQuickView`, with a live
  report and with a made-up stale one). Not seen: the row in the real panel's popup, a click on it, the panel
  showing `Fable`, and the settings dialog with `panelLimit` set to `fable`.
- **The status line logs a reading only on a new response.** An idle session's status line re-runs with the
  figures of its last response; after a usage reset that is the figure from before it. Logging "when a limit
  changed" was tried and wrote two sessions' 86 % and 89 % as new beside the account's 40 %.
- **Each read starts a Claude Code process** (about 1.5 s, 270 MB). `PLAN_USAGE_EVERY` is a
  constant, not a setting.
- **No real lock around the ask.** `refresh_plan_usage` writes `attempted_at` before asking, so a
  report started meanwhile doesn't ask too: when 20 reports are started at once, only one of
  them runs `claude -p`. Two reports that read the file in the same
  instant would still both ask, and a `report --fresh` that comes while another report is asking
  gets the answer from before, not the one being asked for. A lock (`fcntl` on Linux and macOS,
  `msvcrt` on Windows) would close both: a plain report skips while it is held, `--fresh` waits
  for it and then reads the new answer.
- **Two identical `usage` lines in `readings.jsonl`**, rarely, with the same `t` to the
  millisecond. `t` is the time a report started, so two reports would differ: more likely one
  answer written twice. Not explained: `append_reading` writes once per answer.

## The panel figure

- **A session's context as the panel figure.** Today only a plan limit can be clicked in the
  popup to show it in the panel. A session row could be picked the same way, but it's not clear
  which session that means once it closes, or once `/clear` starts a new one in its place
  (`end_reason: "clear"`). Options: the panel falls back to the last limit, or follows "the
  fullest open session" rather than one session.
- **The Windows tray** still picks its icon's figure from an "Icon shows" submenu, Claude or
  Codex, and always the 5-hour window. Like the Plasma popup, clicking a limit in the menu
  could pick it, any window included. The tray's "Show Claude Code" toggle could also become
  the widget's three choices (off, plan limits, plan limits and sessions). Neither has been
  built: the tests can only run `-Print`, not the menu.

## Spend limit in dollars

Behind a Claude apps gateway, newer Claude Code versions add `used_usd`, `limit_usd` and
`period` (daily, weekly or monthly) to `rate_limits.spend_limit`. They arrive about every five
minutes, apart from the percentage, and may be missing. The recorder keeps only
`used_percentage` and `resets_at`. Keeping the dollar fields too would let the popup say
`$314 / $500 monthly`. Only gateway users would see it, so it's untested here.

## Clean up the session files more reliably

Each Claude Code session has a file in `~/.local/state/claude-usage/sessions/`
(`%LOCALAPPDATA%\claude-usage\sessions` on Windows). Old files are removed: `prune()` deletes a
file 8 days after its last write (`KEEP_FILES_FOR`). The gaps:

- **Only `claude-usage report` prunes.** The widgets run it every 30 s, so with a widget running
  the folder stays small. Without one, and with no Claude session running `claude-usage`,
  files pile up, one per session and a few KB each. The status line and the `SessionEnd` hook
  never prune. Pruning from `session-end` would fix it cheaply: it runs once per session and
  isn't on the path of every response. If the status line pruned instead, it could do so at most
  once a day, with a marker file.
- **Files that can't be read are never removed.** `load_records()` skips a file that isn't valid
  JSON or has no `status`, and `prune()` only sees the files `load_records()` returned. Prune
  such files by their modification time instead.
- **Leftover temp files.** `write_json_atomic()` removes its `.tmp-*.json` when writing fails,
  but not when the process is killed between the write and the rename. Nothing removes those.
  Prune `.tmp-*` files older than a minute.
- **Settings backups.** Every `configure` / `unconfigure` that changes `~/.claude/settings.json`
  leaves a `settings.json.bak-<stamp>` beside it. Keep the last few.

Tests: each case with a temp state dir, like the existing `test_listing_and_pruning`.

## Session states

- **"Turn over, only background work left" reads as working.** `claude agents --json` reports a
  session with a background shell, a monitor or a subagent still running as `busy`. Two
  `async: true` hooks, `UserPromptSubmit` and `Stop` / `StopFailure`, could record when each
  turn starts and ends in the session file. "Busy, with no turn open" would then mean
  background work only. A turn that starts without a prompt (a finished background task, a
  monitor event, a `/loop` wake-up) would show as background work until it ends.
- **Counting shells** (Linux only, relies on internals). Bash-tool and Monitor shells are child
  processes of the session's `pid`, with command lines that source Claude Code's shell
  snapshot. They could be counted and named per session.
- **Checked only on a background session:** that a lone background shell keeps a session
  `busy`. Check an interactive session too.
- **Clicking a session could bring up its terminal**, or run `claude attach <id>` for a
  background one. Today a click only marks it seen. There's no reliable way yet to find the
  terminal window of a session's `pid`.
- **Seen marks are kept in memory only**, so they are lost when plasmashell restarts. They could
  go into the applet's config, keyed the same way (`Fmt.seenKey`).
- **The Windows tray** doesn't show the states yet. A session closed without `SessionEnd` shows
  there as `ended` without a time.

## Before publishing

- A screenshot of the panel.
- A name that doesn't read as an official Anthropic product.
- Run the tray icon and its menu on Windows (so far only `-Print`).
- Check in a real panel: the badge, in green for finished sessions too, and that a click on such
  a session's row takes it out of the count (both seen only offscreen); the settings dialog; and
  whether the popup keeps to its content height (`Layout.maximumHeight`; plasmawindowed ignores
  it). Also check that pressing OK or Apply in the settings dialog doesn't undo a limit picked
  in the popup while the dialog was open. The page declares `cfg_panelSource` and
  `cfg_panelLimit` only so Plasma has somewhere to put them; if Plasma writes them back, drop
  them from the page. Picking a limit has run only offscreen (simulated clicks, and `pickPanel`
  called in plasmawindowed). The hover highlight has never been seen.

## Other

- `configure` refuses a status line that's already set. It could chain it instead: run the
  existing command and print its output.
- With Claude set to plan limits only, `claude-usage report` still asks `claude agents --json`
  every 30 s for session states nobody sees. A flag to skip it would save that call. Not
  measured; the call answers in a fraction of a second.
- `main.qml`'s `onExpandedChanged: if (expanded) …` logs "Parameter "expanded" is not declared.
  Injection of parameters into signal handlers is deprecated" (seen in plasmawindowed, Plasma
  6 / Qt 6.11). Spell it `(expanded) => { … }` or read `root.expanded`.
