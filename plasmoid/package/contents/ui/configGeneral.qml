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
    property alias cfg_showClaude: showClaude.checked
    property alias cfg_showCodex: showCodex.checked
    property string cfg_panelSource: "claude"
    onCfg_panelSourceChanged: source.currentIndex = cfg_panelSource === "codex" ? 1 : 0
    // Plasma hands the page each entry's default as well; these give it somewhere to go.
    property bool cfg_showActivityDefault
    property bool cfg_showClosedDefault
    property bool cfg_panelIndicatorDefault
    property bool cfg_showClaudeDefault
    property bool cfg_showCodexDefault
    property string cfg_panelSourceDefault
    property string claudeTest: ""
    property string codexTest: ""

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

    Kirigami.FormLayout {
        QQC2.CheckBox {
            id: showClaude
            Kirigami.FormData.label: "Services:"
            text: "Show Claude Code limits and sessions"
        }
        QQC2.Button {
            text: "Test Claude availability"
            onClicked: checker.connectSource('PATH="$HOME/.local/bin:$PATH" claude-usage report --json')
        }
        QQC2.Label { text: claudeTest; visible: claudeTest !== "" }
        QQC2.CheckBox {
            id: showCodex
            text: "Show Codex limits when available"
        }
        QQC2.Button {
            text: "Test Codex availability"
            onClicked: checker.connectSource('PATH="$HOME/.local/bin:$PATH" codex-usage report --json')
        }
        QQC2.Label { text: codexTest; visible: codexTest !== "" }
        QQC2.ComboBox {
            id: source
            Kirigami.FormData.label: "Panel figure:"
            model: ["Claude", "Codex"]
            onActivated: cfg_panelSource = currentIndex === 1 ? "codex" : "claude"
        }
        QQC2.CheckBox {
            id: showActivity
            Kirigami.FormData.label: "Sessions:"
            text: "Show whether each one is working, needs you or is ready"
            enabled: showClaude.checked
        }
        QQC2.CheckBox {
            id: showClosed
            text: "List closed sessions"
            enabled: showClaude.checked
        }
        QQC2.CheckBox {
            id: panelIndicator
            Kirigami.FormData.label: "Panel:"
            text: "Show how many sessions need you"
            enabled: showClaude.checked && showActivity.checked
        }
    }
}
