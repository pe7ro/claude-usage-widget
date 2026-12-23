// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// The settings page; the entries are in ../config/main.xml.
import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.plasma5support as P5Support

KCM.SimpleKCM {
    property alias cfg_showActivity: showActivity.checked
    property alias cfg_showClosed: showClosed.checked
    property alias cfg_panelIndicator: panelIndicator.checked
    property alias cfg_showCodex: showCodex.checked
    // The three Claude Code choices, as two entries: off, limits, or limits and sessions.
    property bool cfg_showClaude: true
    property bool cfg_showSessions: true
    onCfg_showClaudeChanged: updateClaudeChoice()
    onCfg_showSessionsChanged: updateClaudeChoice()
    Component.onCompleted: updateClaudeChoice()
    // The panel figure is picked in the popup; these only give Plasma somewhere to put it.
    property string cfg_panelSource
    property string cfg_panelLimit
    // Plasma hands the page each entry's default as well; these give it somewhere to go.
    property bool cfg_showActivityDefault
    property bool cfg_showClosedDefault
    property bool cfg_panelIndicatorDefault
    property bool cfg_showClaudeDefault
    property bool cfg_showSessionsDefault
    property bool cfg_showCodexDefault
    property string cfg_panelSourceDefault
    property string cfg_panelLimitDefault
    property string claudeTest: ""
    property string codexTest: ""

    function updateClaudeChoice() {
        (!cfg_showClaude ? claudeOff : cfg_showSessions ? claudeSessions : claudeLimits).checked = true
    }

    function pickClaude(show, sessions) {
        cfg_showClaude = show
        if (show)
            cfg_showSessions = sessions
    }

    P5Support.DataSource {
        id: checker
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName)
            var status = ""
            if (data["exit code"] != 0) {
                status = data["exit code"] == 127 ? "Helper not installed" : "Check failed"
            } else {
                try {
                    var result = JSON.parse(data.stdout)
                    status = sourceName.indexOf("codex-usage") >= 0
                           ? (result.available ? "Ready" : (result.error || "Unavailable"))
                           : !result.limits ? "Unreadable report"
                           : result.limits.five_hour ? "Ready"
                           : "Helper ready; limits appear after a Claude Code response"
                } catch (e) { status = "Unreadable report" }
            }
            if (sourceName.indexOf("codex-usage") >= 0) codexTest = status
            else claudeTest = status
        }
    }

    QQC2.ButtonGroup { id: claudeChoice }

    Kirigami.FormLayout {
        QQC2.RadioButton {
            id: claudeOff
            Kirigami.FormData.label: "Claude Code:"
            text: "Off"
            QQC2.ButtonGroup.group: claudeChoice
            onToggled: if (checked) pickClaude(false, cfg_showSessions)
        }
        QQC2.RadioButton {
            id: claudeLimits
            text: "Plan limits"
            QQC2.ButtonGroup.group: claudeChoice
            onToggled: if (checked) pickClaude(true, false)
        }
        QQC2.RadioButton {
            id: claudeSessions
            text: "Plan limits, sessions and context"
            QQC2.ButtonGroup.group: claudeChoice
            onToggled: if (checked) pickClaude(true, true)
        }
        QQC2.Button {
            text: "Test Claude availability"
            onClicked: checker.connectSource('PATH="$HOME/.local/bin:$PATH" claude-usage report --json')
        }
        QQC2.Label { text: claudeTest; visible: claudeTest !== "" }
        QQC2.CheckBox {
            id: showCodex
            Kirigami.FormData.label: "Codex:"
            text: "Show Codex limits when available"
        }
        QQC2.Button {
            text: "Test Codex availability"
            onClicked: checker.connectSource('PATH="$HOME/.local/bin:$PATH" codex-usage report --json')
        }
        QQC2.Label { text: codexTest; visible: codexTest !== "" }
        QQC2.CheckBox {
            id: showActivity
            Kirigami.FormData.label: "Sessions:"
            text: "Show whether each one is working, needs you or is ready"
            enabled: claudeSessions.checked
        }
        QQC2.CheckBox {
            id: showClosed
            text: "List closed sessions"
            enabled: claudeSessions.checked
        }
        QQC2.CheckBox {
            id: panelIndicator
            Kirigami.FormData.label: "Panel:"
            text: "Show how many sessions need you, or else are finished"
            enabled: claudeSessions.checked && showActivity.checked
        }
        QQC2.Label {
            text: "Click a limit in the popup to show it in the panel."
            opacity: 0.7
        }
    }
}
