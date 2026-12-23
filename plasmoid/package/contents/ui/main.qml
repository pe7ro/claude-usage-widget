// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// Claude Usage: one Claude Code or Codex plan limit in the panel, the one last clicked in the
// popup (the Claude 5-hour limit to begin with), everything else in the popup.
//
// The numbers come from the `claude-usage` command (installed separately, see the README),
// which Claude Code runs as its status line command, and from the optional `codex-usage`
// command; this file only asks them for a report every pollMs (codexPollMs) and renders them.
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.plasma5support as P5Support

import "format.js" as Fmt

PlasmoidItem {
    id: root

    // The data only changes when a Claude Code session gets a response or the report asks Claude
    // Code (at most every 5 minutes), so polling faster buys nothing; the countdowns are
    // recomputed from the clock on the same tick.
    readonly property int pollMs: 30 * 1000
    readonly property int codexPollMs: 120 * 1000
    readonly property real warnAt: 70
    readonly property real criticalAt: 90
    // The settings, ../config/main.xml
    readonly property bool showActivity: Plasmoid.configuration.showActivity
    readonly property bool showClosed: Plasmoid.configuration.showClosed
    readonly property bool panelIndicator: Plasmoid.configuration.panelIndicator
    readonly property bool showClaude: Plasmoid.configuration.showClaude
    // The sessions list, its states and the badge; only with the Claude limits shown.
    readonly property bool claudeSessions: showClaude && Plasmoid.configuration.showSessions
    readonly property bool showCodex: Plasmoid.configuration.showCodex
    // The panel figure: a service ("claude" | "codex") and one of its limits
    // ("five_hour" | "seven_day" | "spend_limit" | "fable"). Picked by clicking a limit in the popup.
    readonly property string panelSource: Plasmoid.configuration.panelSource
    readonly property string panelLimit: Plasmoid.configuration.panelLimit

    property var report: null
    property string error: ""
    property var codexReport: null
    property string codexError: ""
    // Sessions that need you or are finished and were clicked in the popup, as Fmt.seenKey: they
    // no longer count until they wait for you again. Kept in memory only.
    property var seen: ({})
    property real now: Date.now() / 1000

    // Enabled is a setting; section visibility also accounts for Codex auto-detection.
    readonly property bool claudeSectionVisible: showClaude
    readonly property bool codexSectionVisible: showCodex && (codexReport !== null || panelSource === "codex")
    readonly property bool selectedCodex: panelSource === "codex"
    // The selected limit's reading; null while its service is off or has none (Codex has no
    // spend limit).
    readonly property var panelReading: {
        var source = selectedCodex ? (showCodex ? codexReport : null) : (showClaude ? report : null)
        return source && source.limits ? source.limits[panelLimit] || null : null
    }
    readonly property int needsYou: showActivity && claudeSessions ? Fmt.needingYou(report, seen).length : 0
    readonly property int finished: showActivity && claudeSessions ? Fmt.finished(report, seen).length : 0
    // The executable engine runs this through a shell. Plasma's own PATH may lack ~/.local/bin,
    // where claude-usage/install.sh puts the command.
    readonly property string command: 'PATH="$HOME/.local/bin:$PATH" claude-usage report --json'
    readonly property string codexCommand: 'PATH="$HOME/.local/bin:$PATH" codex-usage report --json'
    // The report layout this widget reads; claude_usage.py bumps it only for incompatible changes.
    readonly property int reportVersion: 1

    onShowClaudeChanged: if (showClaude) refresh()
    onShowCodexChanged: if (showCodex) refreshCodex()

    function pickPanel(source, limit) {
        Plasmoid.configuration.panelSource = source
        Plasmoid.configuration.panelLimit = limit
    }

    function toggleSeen(key) {
        var next = Object.assign({}, seen)  // a new object, so the bindings on `seen` update
        if (next[key])
            delete next[key]
        else
            next[key] = true
        seen = next
    }

    // Forgets sessions that no longer wait for you, or wait again after something new.
    function forgetStaleSeen() {
        var keep = {}
        Fmt.unseen(report, null, Fmt.canMarkSeen).forEach(function (s) {
            var key = Fmt.seenKey(s)
            if (seen[key])
                keep[key] = true
        })
        seen = keep
    }

    function refresh() {
        now = Date.now() / 1000
        if (showClaude)
            runner.connectSource(command)
    }

    function refreshCodex() {
        now = Date.now() / 1000
        if (showCodex)
            codexRunner.connectSource(codexCommand)
    }

    P5Support.DataSource {
        id: codexRunner
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName)
            if (data["exit code"] == 127) {
                root.codexError = "codex-usage helper is not installed"
                return
            }
            if (data["exit code"] != 0) {
                root.codexError = "codex-usage report failed"
                return
            }
            var reading
            try { reading = JSON.parse(data.stdout) }
            catch (e) { root.codexError = "unreadable Codex report"; return }
            if (reading.version !== 1) {
                root.codexError = "incompatible codex-usage report; upgrade the helper"
                return
            }
            if (!reading.available) {
                root.codexError = reading.error || "Codex limits unavailable"
                return
            }
            root.codexReport = reading
            root.codexError = ""
        }
    }

    P5Support.DataSource {
        id: runner
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName)
            if (data["exit code"] == 127) {
                root.error = "the claude-usage command is not installed (README, part 1)"
                return
            }
            if (data["exit code"] != 0) {
                root.error = (data.stderr || "").trim() || ("report exited with " + data["exit code"])
                return
            }
            var report
            try {
                report = JSON.parse(data.stdout)
            } catch (e) {
                root.error = "unreadable report: " + e
                return
            }
            if (report.version !== root.reportVersion) {
                root.error = "claude-usage reports version " + report.version + ", this widget reads "
                           + root.reportVersion + ": upgrade both"
                return
            }
            root.report = report
            root.error = ""
            root.forgetStaleSeen()
        }
    }

    Timer {
        interval: root.pollMs
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    Timer {
        interval: root.codexPollMs
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refreshCodex()
    }

    onExpandedChanged: if (expanded) { refresh(); refreshCodex() }

    toolTipMainText: "Plan usage"
    toolTipSubText: {
        var lines = []
        if (claudeSectionVisible)
            lines.push("Claude\n" + Fmt.tooltip(report, now, error, showActivity && claudeSessions, seen))
        if (codexSectionVisible) {
            var limits = codexReport && codexReport.limits ? codexReport.limits : {}
            lines.push("Codex" + (codexError ? (codexReport ? " · stale: " : " · ") + codexError : "") + "\n"
                       + Fmt.limitSummary("5-hour", limits.five_hour, now) + "\n"
                       + Fmt.limitSummary("7-day", limits.seven_day, now))
        }
        return lines.length ? lines.join("\n\n") : "No service enabled. Open widget settings."
    }

    compactRepresentation: CompactView {
        limit: root.panelReading
        windowTag: Fmt.windowTag(root.panelLimit)
        now: root.now
        failed: !root.selectedCodex && root.showClaude && root.error !== ""
        stale: root.selectedCodex ? root.codexReport !== null && root.codexError !== ""
                                  : !!root.panelReading && root.panelReading.stale === true
        service: root.selectedCodex ? "Codex" : "Claude"
        showService: root.codexSectionVisible || root.selectedCodex
        unavailableText: root.selectedCodex ? (!root.showCodex ? "disabled"
                         : root.codexReport === null && root.codexError ? "unavailable" : "")
                         : (!root.showClaude ? "disabled" : "")
        warnAt: root.warnAt
        criticalAt: root.criticalAt
        dotEnabled: root.claudeSessions && root.showActivity && root.panelIndicator
        needsYou: root.needsYou
        finished: root.finished
        onActivated: root.expanded = !root.expanded
    }

    fullRepresentation: FullView {
        report: root.report
        codexReport: root.codexReport
        codexError: root.codexError
        codexSectionVisible: root.codexSectionVisible
        claudeSectionVisible: root.claudeSectionVisible
        sessionsVisible: root.claudeSessions
        panelSource: root.panelSource
        panelLimit: root.panelLimit
        onLimitPicked: (source, limit) => root.pickPanel(source, limit)
        now: root.now
        error: root.error
        warnAt: root.warnAt
        criticalAt: root.criticalAt
        showActivity: root.showActivity
        showClosed: root.showClosed
        seen: root.seen
        onSeenToggled: key => root.toggleSeen(key)
    }
}
