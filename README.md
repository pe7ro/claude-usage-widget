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

The helper asks the local `codex app-server` once per reading and exits. It never starts a model
turn, reads auth files or prints credentials ([more](https://github.com/pe7ro/claude-usage-widget/wiki/How-it-works#codex-limits)).

## How it gets the numbers

Claude Code hands its **status line command** a JSON snapshot after each response, with the
session's context and the plan limits. `claude-usage` is that command: it keeps the newest
snapshot of every session in a file, and `claude-usage report` puts them together. The report
also asks Claude Code which sessions are open and, at most every 5 minutes, for the limits the
status line doesn't have, such as Fable's weekly one. No model is called, no tokens are spent and
no credentials file is read.

[How it works](https://github.com/pe7ro/claude-usage-widget/wiki/How-it-works) has the details: which reading counts when several sessions
report, and what happens after a reset.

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
else may read it too: [every field](https://github.com/pe7ro/claude-usage-widget/wiki/JSON-report). `report --fresh` asks Claude Code for new
figures, `report --no-fetch` never does.

The report uses each session's newest reading only. `claude-usage log on` keeps every reading in
a file as well: [Readings log](https://github.com/pe7ro/claude-usage-widget/wiki/Readings-log).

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

`windows/claude-usage-tray.ps1` shows the 5-hour percentage of Claude Code or Codex as a coloured
icon in the notification area; its menu has the other limits and the Claude sessions. It runs in
Windows PowerShell 5.1, which comes with Windows 10 and 11, and needs nothing beyond part 1. The
tests check its text on Windows, but the icon and its menu haven't run there yet.

```powershell
# a quick check: prints what the icon, tooltip and menu would show
powershell -NoProfile -ExecutionPolicy Bypass -File windows\claude-usage-tray.ps1 -Print
```

[Windows tray](https://github.com/pe7ro/claude-usage-widget/wiki/Windows-tray) says how to start it at login, and lists its options.

## Good to know

- The figures are as of the last reading, and say when that was ("as of 10:07"). Usage outside
  Claude Code may show up later.
- A status line hides the footer's keyboard hints (`esc to interrupt`, `? for shortcuts`), even
  though this one prints nothing.
- More on when the figures update, and on what can look wrong but isn't:
  [Good to know](https://github.com/pe7ro/claude-usage-widget/wiki/Good-to-know).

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

The [wiki](https://github.com/pe7ro/claude-usage-widget/wiki) has the details this page leaves out. A change to
how the figures are read, to the JSON report or to the tray's options needs an edit there too.

Before publishing: a screenshot of the panel, and a name that doesn't read as an official
Anthropic product. (`docs/popup.png` shows made-up sessions.) More in
[`FUTURE_WORK.md`](FUTURE_WORK.md).

## License

MIT, see [LICENSE](LICENSE). Every source file carries its SPDX tags.
