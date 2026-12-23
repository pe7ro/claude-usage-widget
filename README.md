# Claude Usage

[![Tests](https://github.com/pe7ro/claude-usage-widget/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/pe7ro/claude-usage-widget/actions/workflows/tests.yml)

Your Claude Code and optional Codex plan limits (5-hour and weekly), every Claude Code session's
free context, and whether each session is working, needs you or is ready for your next prompt,
visible outside the session: in a terminal, to another Claude session that paces its work by
them, in the KDE Plasma panel, or in the Windows notification area.

It comes in three parts:

1. **The `claude-usage` command**, one standard-library Python script for Linux, macOS and
   Windows. Claude Code runs it as its status line command, and it keeps the figures in files.
   `claude-usage` prints them, and `claude-usage report --json` hands them to scripts and widgets.
2. **Widgets** that show those figures: a KDE Plasma 6 panel widget, and a Windows tray icon
   (not yet tested on Windows).
3. **The optional `codex-usage` command**, a standard-library Python helper that reads the
   signed-in Codex account's plan limits through the local Codex CLI app-server.

Claude display needs part 1. The widgets can show Codex alone when the optional helper is
installed and Claude is disabled in their settings. Part 1 needs nothing else.

### Optional Codex limits

Install the Codex CLI and sign in to an account with Codex plan limits. On Linux or macOS, run
`bash codex-usage/install.sh`; this copies `codex-usage` to `~/.local/bin`. On Windows, copy
`codex-usage/codex_usage.py` to `%LOCALAPPDATA%\claude-usage\codex_usage.py` alongside the Claude
script. Run `codex-usage report --json` (or `py codex_usage.py report --json` on Windows) to
check availability. `CODEX_USAGE_CODEX` can name a Codex executable outside PATH.
To remove the helper on Linux or macOS, run `bash codex-usage/uninstall.sh`. On Windows, remove
the copied `codex_usage.py` file. Neither action signs out of Codex or removes the widgets.

The helper starts `codex app-server` on local stdio for each read, completes its handshake,
asks for `account/rateLimits/read`, and exits. It never starts a model turn, reads auth files,
or prints credentials. Its JSON report is separate from `claude-usage report --json`: version 1
contains `available`, `status`, `error`, and `limits.five_hour` / `limits.seven_day`. Each available
window has `used_percentage`, `resets_at`, `as_of`, and `expired`. A missing window is `null`.
The [Codex app-server protocol](https://learn.chatgpt.com/docs/app-server) is experimental, so
an updated CLI may require a helper update.

## How it gets the numbers

There is no documented way to read Claude plan usage from outside a Claude Code session: no
CLI command, nothing in `claude -p --output-format json`, and the transcript files are an
internal format. The one documented source is the JSON Claude Code pipes into its
**status line command** after each response
([docs](https://code.claude.com/docs/en/statusline)): `context_window.*`, for claude.ai
Pro/Max logins `rate_limits.five_hour` / `seven_day`, and behind a Claude apps gateway that sets
one, `rate_limits.spend_limit` (each with `used_percentage`, `resets_at`). The status line runs
locally and spends no tokens.

```
Claude Code session ─┐  status line command, after every response
Claude Code session ─┼─> claude-usage statusline ──> ~/.local/state/claude-usage/sessions/<id>.json
Claude Code session ─┘  SessionEnd hook ─> claude-usage session-end  (marks the file ended)

terminal, Claude session, script ───────────> claude-usage report [--json]
                                              ├─ reads the session files
                                              └─ asks claude agents --json which sessions are open
Plasma widget ── every 30 s ──> claude-usage report --json ──> panel text + popup
Windows tray  ── every 30 s ──> claude_usage.py report --json ──> icon + menu
```

**The weekly limit of one model** (Fable's, on plans that have one) is not in the status line.
Claude Code's `/usage` screen shows it, and a headless Claude Code hands out the same data as
JSON: `report` starts `claude -p` with one `get_usage` control request, at most every 5 minutes
(it takes about 1.5 s and 270 MB), and keeps the answer in `plan-usage.json` beside the session
files. No model is called, nothing is added to the transcripts and no credentials file is read.
Claude Code marks that answer's shape experimental, so a later version may change it: the
report then says the per-model limits are unavailable and keeps the rest. Seen on 2.1.325.
`report --no-fetch` shows the stored reading and never starts Claude Code; `report --fresh` asks
unless Claude Code was asked in the last minute, for a script about to start something costly.

The plan limits are account-wide, and each session only reports them as of its own last
response. So the report takes the window with the latest `resets_at`, and within it the newest
reading. That reading is timed by the response it came from, not by when the status line last
ran, so a session whose status line re-runs without a new response can't roll the number back.
(The status line also re-runs when a prompt cache expires or a window resets.) Readings taken
within 5 minutes of the newest are compared by value and the highest wins, because parallel
sessions report in the order their responses end. Newest rather than highest matters after a
usage reset: usage drops to 0 but `resets_at` stays the same. So a newest reading 20 or more
points below the highest counts as a reset and wins at once. A smaller drop shows up once the
higher reading is 5 minutes old. Claude Code drops a window from
its JSON once `resets_at` passes; the last reading is kept so the report can say "reset at
12:00" rather than "no data".

The `get_usage` answer has the 5-hour and 7-day figures too, and the report counts it as one
more reading, timed by when Claude Code was asked. Headless sessions (`claude -p`) run no status
line, so while only they run, that answer is the only new reading. It knows the account as of
when it was asked: a status line reading of a window that had reset by then gives way to it, also
when the answer names no window (none is open: `0%` with no reset time).

Which sessions are still open, and what each is doing, comes from `claude agents --json`. The
[docs](https://code.claude.com/docs/en/agent-view) call it the supported way to read session
state from outside Claude Code. It lists every session whose process is alive, interactive and
background, with the same session id as the status line. Each one is *working*, *waiting* for
you (a permission prompt, a question) or *idle*, ready for your next prompt. The report runs it
each time, about 0.2 s, and it doesn't start Claude Code's background-session service. A
session file whose session isn't listed is *closed*, even when no `SessionEnd` came, as when a
terminal is closed. Background shells, monitors and subagents count as working: a session
whose turn has ended reads *working* until they finish.

## Part 1: the `claude-usage` command

Needs Python 3.10+, and Claude Code with a claude.ai Pro or Max login for the plan limits (an
API-key login still gets the context figures).

### Install on Linux or macOS

```bash
claude-usage/install.sh     # again = upgrade
claude-usage                # after the next response in any Claude Code session
```

It copies the script to `~/.local/bin/claude-usage` and adds two entries to
`~/.claude/settings.json`. Everything else in the file stays, and the file is backed up to
`settings.json.bak-<stamp>` whenever it changes:

```json
"statusLine": {"type": "command", "command": "/home/you/.local/bin/claude-usage statusline"},
"hooks": {"SessionEnd": [{"matcher": "", "hooks": [{"type": "command", "command": "/home/you/.local/bin/claude-usage session-end"}]}]}
```

It refuses to replace a `statusLine` you already have. `claude-usage/uninstall.sh` removes exactly
those entries and the command. The session files stay; the script prints where they are. The
python3 that ships with macOS is 3.9, so install a newer one first (python.org or Homebrew).

### Install on Windows

With Python 3.10+ from python.org, which brings the `py` launcher. Where there is no `py`,
`configure` uses `python`. In PowerShell, from the repo folder:

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\claude-usage"
Copy-Item claude-usage\claude_usage.py "$env:LOCALAPPDATA\claude-usage\"
py "$env:LOCALAPPDATA\claude-usage\claude_usage.py" configure
py "$env:LOCALAPPDATA\claude-usage\claude_usage.py"            # the report
```

`configure` writes the same two entries, with the command as
`py "C:/Users/you/AppData/Local/claude-usage/claude_usage.py"`: forward slashes and a bare
launcher, so that it runs whether Claude Code goes through Git Bash or PowerShell. The session
files live in `%LOCALAPPDATA%\claude-usage\sessions`. `unconfigure` removes the entries again.
The tests run on Windows too, but the steps above haven't been tried there with Claude Code yet.

### Use

`claude-usage` (the same as `claude-usage report`):

```
5-hour   34%  resets 16:40 (in 2h 13m)  as of 14:27
7-day    12%  resets Mon 09:00 (in 4d 3h)  as of 14:27
Fable    2%  resets Mon 09:00 (in 4d 3h)  as of 14:25  (1 of its 50 points of the 7-day limit)

example-app                  Opus       810k free of 1M (81%)      ready 2m ago   ~/work/example-app
api-server                   Sonnet     640k free of 1M (64%)      needs you (permission prompt)   ~/work/api-server
```

The state is `working`, `needs you (...)`, `ready 2m ago`, `closed 5m ago` or `cleared 5m ago`
(ended by `/clear`). When `claude agents
--json` can't be run, it is `active` or `idle` by the time of the last response, as before, and
the report says why.

The status line itself prints nothing into Claude Code. With `statusline --print` in the
`statusLine.command`, Claude Code shows `ctx 812k free (81%) · 5h 34% → 16:40 · 7d 12%` there.

`claude-usage report --json` gives the same as JSON. It is what the widgets read, and anything
else may read it too:

| Field | |
|---|---|
| `version` | `1`, raised only for an incompatible change |
| `generated_at` | epoch seconds, like every time below |
| `limits.five_hour`, `.seven_day`, `.spend_limit` | `null` before the first reading, else: |
| &nbsp;&nbsp;`used_percentage` | 0–100 |
| &nbsp;&nbsp;`resets_at` | when the window resets, or `null` |
| &nbsp;&nbsp;`as_of` | when the response this reading came from ended, or when Claude Code was asked |
| &nbsp;&nbsp;`expired` | `resets_at` has passed: usage since then is unknown until the next reading |
| &nbsp;&nbsp;`session_id` | the session that reported it, `null` for Claude Code's `get_usage` answer |
| &nbsp;&nbsp;`source` | `statusline` (a session's response) or `usage` (the `get_usage` answer) |
| `limits.fable` | the weekly limit of the Fable models, `null` when the account has none or it hasn't been read. Fields as above without `session_id`, and: |
| &nbsp;&nbsp;`as_of` | when Claude Code was asked |
| &nbsp;&nbsp;`stale` | the last attempt to ask failed; the figure is the one from `as_of` |
| &nbsp;&nbsp;`weekly_used`, `weekly_allowance` | this limit in points of the 7-day one: how many it has used and may use (`1` and `50`), or `null` |
| &nbsp;&nbsp;`display_name`, `source` | Claude Code's label for the model (`Fable`); `usage` |
| `model_limits[]` | every per-model weekly limit Claude Code lists, in the form of `limits.fable` (which is the one named Fable) |
| `plan_usage` | `available`: whether the account has plan limits (`null` before the first answer); `error`: why the last attempt to ask failed, or `null` |
| `live` | `available`: whether `claude agents --json` answered; `error`: why not, or `null` |
| `sessions[]` | open sessions, sessions with a response in the last 24 hours, and ended ones for 6 hours after their end (or after their last response, when the end time is unknown). Those that need you come first, then active, idle, ended. Fields: `session_id`, `title`, `model`, `model_short`, `project_dir`, `cwd`, `cwd_display`, `context` (`size`, `used_percentage`, `remaining_percentage`, `free_tokens`, each `null` until measured), `cost_usd` (API-equivalent), `state` (`active`, `idle` after 30 min without a response, `ended`), `last_response_at`, `ended_at`, `end_reason`, `claude_version`, plus the fields below |
| &nbsp;&nbsp;`live` | `true` while Claude Code lists the session as open, `false` once it doesn't (then `state` is `ended`, with `ended_at` `null` unless `SessionEnd` ran), `null` without the list |
| &nbsp;&nbsp;`activity` | `working`, `needs_input` or `ready` while open, else `null` |
| &nbsp;&nbsp;`waiting_for` | with `needs_input`: what it waits for, as Claude Code says it (`permission prompt`, `input needed`, `sandbox request`, `worker request`, `dialog open`), `failed` for a failed background task, else `null` |
| &nbsp;&nbsp;`kind` | `interactive` or `background`, `null` when not listed |

The JSON is ASCII: other characters come `\u`-escaped.

### Keep every reading

The session files hold only each session's newest reading. `claude-usage log on` also appends
every reading to `readings.jsonl` in the state folder (`claude-usage log` prints the path and
whether it's on; `log off` stops it and keeps the file):

- one line when a session gets a response: `t`, `source: "statusline"`,
  `session`, `model`, `effort`, the session's `cost_usd`, `input_tokens` and `output_tokens`
  so far, and `limits` (each window's `used_percentage` and `resets_at`);
- one line each time Claude Code is asked for the per-model limits: `t`, `source: "usage"`,
  `limits` (the 5-hour and 7-day figures of that answer) and `models`.

No folder, title or prompt is written. The file is never pruned: about 150 bytes a line.

### Let Claude sessions watch the limits

[`claude-usage/memory-template.md`](claude-usage/memory-template.md) tells a session to check
`claude-usage` at the start, at each milestone and before heavy steps, to say what a heavy step
will cost, and what to do near a limit (thresholds 80 % and 85 %, meant to be adjusted). Use it in
one of these ways:

- **Every session on the machine:** copy it to `~/.claude/plan-usage-limits.md` and add the line
  `@~/.claude/plan-usage-limits.md` to `~/.claude/CLAUDE.md` (or paste its text there).
- **One project:** save it as a memory. Copy it into that project's memory folder,
  `~/.claude/projects/<project path, / as ->/memory/`. Then add
  `- [Plan usage limits](plan-usage-limits.md) — check claude-usage at milestones` to the
  `MEMORY.md` beside it. Or paste it into a session and ask Claude to remember it.
- **A team's process document:** copy its list into it.

The front matter at the top is for the memory form. It does no harm in the others.

## Part 2: the KDE Plasma widget

- **Panel**: the limit picked in the popup (Claude Code's 5-hour limit to begin with), the
  percentage large over the time left until it resets (`34%` over `2h 13m`). Amber from 70 %,
  red from 90 %. `—` over `reset` once the window has reset, `—` over `no data` before the
  first reading. The bottom line names any window but the 5-hour one (`7d · 4d 3h`, `spend`, `Fable · 4d 3h`),
  and with Codex in use the service too (`Codex · 2h 13m`, `Codex 7d · 4d 3h`, or
  `Codex · stale` after a failed refresh). In a vertical panel the name gets a line of its
  own. An amber badge in the corner counts the sessions that need you (`9+` beyond nine). While
  none does, a green one counts the finished sessions: those that have answered and are ready for
  your next prompt. The tooltip names both.
- **Popup**: the Codex 5-hour and 7-day limits, when in use, then Claude Code's, with reset
  times, plus a spend limit if your organization's Claude apps gateway sets one and the
  weekly Fable limit if the plan has one (with what it is of the 7-day limit: `1 of its 50
  weekly points`; `stale` when Claude Code couldn't be asked). Click a limit
  to show it in the panel; the one shown there has an accent background. Then every open
  Claude Code session and every other one from the last 24 hours: title, model, the share of
  its context in use (large, amber and red like the limits), what's free (`840k free of 1M`),
  API-equivalent cost, working directory. Sessions that need you come
  first. The color of a session's context bar says what it is doing:
  - blue: working;
  - amber: needs you, with the reason on a line of its own ("Waiting for your permission");
  - green: ready for your next prompt;
  - grey: closed, or `cleared` when `/clear` started a new session in its place.

  The row says the same in words. Click a session that needs you or is finished to mark it
  *seen*: it stops counting in the badge and the tooltip until it waits for you again, after a
  new response or for another reason. Click again to undo. A session that never got a prompt, as
  after `/clear`, says *ready* over an empty bar and doesn't count as finished. Seen marks last
  until plasmashell restarts. Drag the popup's edge to resize it; Plasma remembers the size, but
  never taller than what there is to show.
- **Settings** (right-click > *Configure Claude Usage*): show Claude Code's plan limits and
  sessions, its plan limits only, or nothing of Claude; show Codex or not; test each service's
  availability; show session states or not, list closed sessions or not, and control the panel
  badge. The panel figure isn't chosen here but in the popup. Both services are enabled by
  default, but a missing or signed-out Codex stays hidden, unless the panel already shows a
  Codex limit. A failed Codex refresh keeps the last reading in muted gray and marks it stale.

![The popup: both plan limits, then five sessions: one needs you, two are working, one is ready, one is closed](docs/popup.png)

Needs KDE Plasma 6 and part 1.

```bash
claude-usage/install.sh                # part 1, if not done yet
plasmoid/install.sh                    # the widget; again = upgrade
plasmawindowed io.github.pe7ro.claudeusage   # try it in a window
```

Then right-click the panel > *Add or Manage Widgets* > **Claude Usage**. After an upgrade, a
widget that's already in the panel runs the old QML until `systemctl --user restart
plasma-plasmashell`. The widget runs `claude-usage report --json` every 30 s, from
`~/.local/bin` or anywhere on the PATH, and says so when it can't find it.
`plasmoid/uninstall.sh` removes the widget and nothing else.
When Codex is enabled, the widget asks `codex-usage report --json` about every 2 minutes and
whenever the popup opens. Its limits show in the popup, ready to pick for the panel, once the
optional helper is installed and signed in.

## Windows tray icon (untested)

`windows/claude-usage-tray.ps1` shows the selected service's 5-hour percentage as a coloured icon
in the notification area: blue, amber from 70 %, red from 90 %, `—` once the window has reset or
before the first reading, `!` on a Claude error. Claude uses a square; Codex uses a circle. The
tooltip names the selected service. A left or right click opens a menu with labeled limits from
both services (Claude's weekly Fable limit among them) and the Claude sessions; hovering a session shows its folder and cost. The menu can
enable either service, select and save the icon source, and test availability. Codex refreshes
about every 2 minutes. A failed refresh shows the last Codex reading as stale with a gray icon.
It runs in Windows PowerShell 5.1, which comes with Windows 10 and 11, and needs nothing beyond
part 1.

```powershell
# a quick check: prints what the icon, tooltip and menu would show
powershell -NoProfile -ExecutionPolicy Bypass -File windows\claude-usage-tray.ps1 -Print
```

To start it at login, put a shortcut in the Startup folder (Win+R, `shell:startup`) with the
target `powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File
"C:\path\to\claude-usage-tray.ps1"`. Windows 11 puts new tray icons in the overflow: drag it onto
the taskbar, or turn it on under Settings > Personalization > Taskbar > Other system tray icons.
Options: `-Script` (default `%LOCALAPPDATA%\claude-usage\claude_usage.py`), `-Python` (default
`py`, else `python`), `-PollSeconds` (30), `-CodexScript` (default
`%LOCALAPPDATA%\claude-usage\codex_usage.py`).

The tests run it with `-Print` on Windows, in PowerShell 5.1 and 7, for Claude and Codex. That
checks the parsing, the error messages and the text; the tray icon and its menu themselves have
not run on Windows yet. It doesn't show the session states (working, needs you, ready) yet. A
session closed without `SessionEnd` shows as `ended`, without a time.

The same report could drive a macOS menu bar item (SwiftBar and xbar show a script's output) or
GNOME's Argos extension. Neither is built.

## Good to know

- **The figures update when a Claude Code session gets a response, or when the report asks
  Claude Code** (at most every 5 minutes, and only while something asks for a report: a widget,
  or `claude-usage` in a terminal or a script). Otherwise the report shows the last reading and
  says when it was taken ("as of 10:07").
- **Usage outside Claude Code may not show up until later.** Chats in claude.ai web or the desktop
  app likely count against the same plan limit (not confirmed from the Claude Code docs). If so,
  the report only sees them at the next Claude Code response.
- **The Fable limit is up to 5 minutes old**, and is read only while something asks for a
  report: a widget, or `claude-usage` in a terminal.
- **A usage reset shows up with the next reading after it** (a response, or the next answer to
  `get_usage`), like any other change to the limits. A drop of less than 20 points waits until the last higher reading is 5 minutes
  old, as described above.
- **A status line hides the footer's keyboard hints** (`esc to interrupt`, `? for shortcuts`).
  This happens even though this one prints nothing.
- "Free context" is the whole window. Auto-compact starts before it reaches 0.
- Observed on Claude Code 2.1.281, not documented: the status line also runs for background
  (daemon) sessions, and a changed `statusLine.command` makes every open session run it at once.
  Undocumented: whether `SessionEnd` fires on Ctrl+C or when the terminal is closed. It doesn't
  matter while `claude agents --json` works, since a session missing from it counts as closed
  (after a minute's grace: a new session may not be listed yet). Without it, a session that
  never reports its end turns *idle* after 30 min without a response and leaves the list after
  24 h.
- **The session states need `claude agents --json`.** The report runs `claude` from the PATH,
  or from `~/.local/bin`, where the native installer puts it. `CLAUDE_USAGE_CLAUDE` names
  another command. With agent view turned off (`disableAgentView`,
  `CLAUDE_CODE_DISABLE_AGENT_VIEW`), Claude Code refuses to list sessions. The widget then says
  "Session states unavailable" and falls back to active / idle.
- A finished background session reads *ready* until Claude Code's supervisor stops its process,
  about an hour after it was last attached, and *closed* after that.
- Claude Code lists a background session that is waiting for its first prompt, as one is right
  after `/clear`, as *blocked*. Until that first prompt, the report shows it as *ready*. It
  shows it as *needs you* only when a prompt or dialog is actually open.
- A session seen for the first time takes its last-activity time from the modification time of
  its transcript file (`transcript_path` in the status line JSON). Only the time is read, never
  the contents.
- Session files are `0600`, hold the full status line JSON (paths, model, cost), and are deleted
  8 days after their last update.

## Develop

```bash
python3 -m unittest discover -s tests   # the commands, against temp dirs only, and the tray's text where there is a PowerShell
node --test tests/format.test.js        # the widget's display text
bash codex-usage/install.sh && codex-usage report --json   # optional Codex limits
codex app-server generate-ts --out /tmp/codex-protocol      # the protocol codex_usage.py speaks
plasmoid/install.sh && plasmawindowed io.github.pe7ro.claudeusage
journalctl --user -b | grep -i claudeusage   # QML errors when it runs in the panel
pwsh -File windows/claude-usage-tray.ps1 -Print -Python python3 -Script claude-usage/claude_usage.py
```

```
claude-usage/claude_usage.py                  status line writer, hook, report, settings merge
claude-usage/install.sh, uninstall.sh         part 1 on Linux and macOS
claude-usage/memory-template.md               for Claude sessions: watch the limits
codex-usage/codex_usage.py                    optional Codex app-server rate-limit reader
codex-usage/install.sh, uninstall.sh          install or remove the optional helper
plasmoid/install.sh, uninstall.sh             part 2
plasmoid/package/metadata.json                KPackage metadata (Plasma/Applet)
plasmoid/package/contents/config/             settings: main.xml (entries), config.qml (pages)
plasmoid/package/contents/ui/main.qml         polling, tooltip, the two representations
plasmoid/package/contents/ui/CompactView.qml  panel text and badge
plasmoid/package/contents/ui/FullView.qml     popup; LimitRow.qml / SessionRow.qml are its rows
plasmoid/package/contents/ui/Bar.qml          the bars, drawn so their color can change
plasmoid/package/contents/ui/configGeneral.qml  the settings page
plasmoid/package/contents/ui/format.js        every piece of display text
windows/claude-usage-tray.ps1                 Windows tray icon; -Print for a text dump
tests/                                        unittest and node tests, status line fixtures
.github/workflows/tests.yml                   runs them on Linux and Windows
CHANGELOG.md                                  what changed in each version
docs/                                         README images
```

Before publishing: a screenshot of the panel, and a name that doesn't read as an official
Anthropic product. (`docs/popup.png` shows made-up sessions.) More in
[`FUTURE_WORK.md`](FUTURE_WORK.md).

## License

MIT, see [LICENSE](LICENSE). Every source file carries its SPDX tags.
