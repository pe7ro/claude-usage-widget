// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// The popup: the Codex plan limits (when in use), Claude Code's, then every Claude Code session
// seen lately.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

import "format.js" as Fmt

ColumnLayout {
    id: full

    property var report: null
    property var codexReport: null
    property string codexError: ""
    property bool codexSectionVisible: false
    property bool claudeSectionVisible: true
    property real now: 0
    property string error: ""
    property real warnAt: 70
    property real criticalAt: 90
    property bool showActivity: true
    property bool showClosed: true
    property var seen: ({})  // Fmt.seenKey of each session marked seen
    signal seenToggled(string key)

    readonly property var limits: report && report.limits ? report.limits : ({})
    readonly property var codexLimits: codexReport && codexReport.limits ? codexReport.limits : ({})
    // The last reading is kept when a refresh fails; with none yet there's nothing to call stale.
    readonly property bool codexStale: codexReport !== null && codexError !== ""
    readonly property var allSessions: report && report.sessions ? report.sessions : []
    readonly property var sessions: showClosed ? allSessions : allSessions.filter(s => s.state !== "ended")
    // Missing altogether from a claude-usage older than the session states: then nothing to say.
    readonly property string liveError: showActivity && report && report.live && !report.live.available
                                        ? (report.live.error || "unknown error") : ""

    // Plasma remembers a popup's size (popupWidth in the applet config) and only the minimum
    // overrides it, so the minimum is what makes an existing popup wider.
    Layout.minimumWidth: Kirigami.Units.gridUnit * 26
    Layout.preferredWidth: Kirigami.Units.gridUnit * 28
    Layout.minimumHeight: implicitHeight
    Layout.preferredHeight: implicitHeight
    // No taller than its content: a size remembered from a day with more sessions would
    // otherwise spread the rows apart. (The session list scrolls beyond its own cap anyway.)
    Layout.maximumHeight: implicitHeight
    spacing: Kirigami.Units.smallSpacing

    SectionHeading {
        visible: full.codexSectionVisible
        text: "Codex plan limits"
    }

    LimitRow {
        visible: full.codexSectionVisible
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        label: "5 hours"
        limit: full.codexLimits.five_hour || null
        now: full.now
        warnAt: full.warnAt
        criticalAt: full.criticalAt
        stale: full.codexStale
    }

    LimitRow {
        visible: full.codexSectionVisible
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        label: "7 days"
        limit: full.codexLimits.seven_day || null
        now: full.now
        warnAt: full.warnAt
        criticalAt: full.criticalAt
        stale: full.codexStale
    }

    PlasmaComponents.Label {
        Layout.fillWidth: true
        visible: full.codexSectionVisible && full.codexError !== ""
        text: "Codex: " + full.codexError
        font: Kirigami.Theme.smallFont
        wrapMode: Text.WordWrap
        opacity: 0.7
    }

    SectionHeading {
        visible: full.claudeSectionVisible
        // Below the Codex section, if it's there; otherwise at the top.
        Layout.topMargin: full.codexSectionVisible ? Kirigami.Units.largeSpacing : 0
        text: "Claude Code plan limits"
    }

    LimitRow {
        visible: full.claudeSectionVisible
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        label: "5 hours"
        limit: full.limits.five_hour || null
        now: full.now
        warnAt: full.warnAt
        criticalAt: full.criticalAt
    }

    LimitRow {
        visible: full.claudeSectionVisible
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        label: "7 days"
        limit: full.limits.seven_day || null
        now: full.now
        warnAt: full.warnAt
        criticalAt: full.criticalAt
    }

    LimitRow {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        visible: full.claudeSectionVisible && !!full.limits.spend_limit
        label: "Spend limit"
        limit: full.limits.spend_limit || null
        now: full.now
        warnAt: full.warnAt
        criticalAt: full.criticalAt
    }

    SectionHeading {
        visible: full.claudeSectionVisible
        Layout.topMargin: Kirigami.Units.largeSpacing
        text: "Sessions"
    }

    PlasmaComponents.Label {
        Layout.fillWidth: true
        visible: full.claudeSectionVisible && full.liveError !== ""
        text: "Session states unavailable: " + full.liveError
        font: Kirigami.Theme.smallFont
        wrapMode: Text.WordWrap
        opacity: 0.6
    }

    PlasmaComponents.ScrollView {
        id: scroll
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.smallSpacing
        Layout.preferredHeight: Math.min(list.contentHeight, Kirigami.Units.gridUnit * 26)
        visible: full.claudeSectionVisible && full.sessions.length > 0

        ListView {
            id: list
            model: full.sessions
            spacing: Kirigami.Units.largeSpacing
            clip: true
            interactive: contentHeight > height
            delegate: SessionRow {
                required property var modelData
                // Leave room for the scroll bar instead of drawing under it.
                width: ListView.view.width - (scroll.QQC2.ScrollBar.vertical.visible
                                              ? scroll.QQC2.ScrollBar.vertical.width + Kirigami.Units.smallSpacing : 0)
                session: modelData
                now: full.now
                warnAt: full.warnAt
                criticalAt: full.criticalAt
                showActivity: full.showActivity
                seen: !!full.seen[Fmt.seenKey(modelData)]
                onToggled: key => full.seenToggled(key)
            }
        }
    }

    PlasmaComponents.Label {
        Layout.fillWidth: true
        visible: full.claudeSectionVisible && full.sessions.length === 0
        text: full.allSessions.length > 0 ? "No open Claude Code session. Closed ones are hidden in the settings."
                                          : "No Claude Code session seen in the last 24 hours."
        wrapMode: Text.WordWrap
        opacity: 0.7
    }

    PlasmaComponents.Label {
        Layout.fillWidth: true
        visible: full.claudeSectionVisible && full.error !== ""
        text: "Claude: " + full.error
        color: Kirigami.Theme.negativeTextColor
        wrapMode: Text.WordWrap
    }

    PlasmaComponents.Label {
        Layout.fillWidth: true
        visible: !full.claudeSectionVisible && !full.codexSectionVisible
        text: "No service enabled or available. Open widget settings to choose a service."
        wrapMode: Text.WordWrap
        opacity: 0.7
    }

    // Takes any height left over, should the popup still be taller, so the rows stay together.
    Item {
        Layout.fillHeight: true
    }

    PlasmaComponents.Label {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.largeSpacing
        text: [full.claudeSectionVisible ? "Claude limits and context update whenever a Claude Code session gets a response, session states every 30 s. Plan limits need a claude.ai Pro or Max login." : "",
               full.codexSectionVisible ? "Codex limits update about every 2 minutes and whenever this opens." : "",
               "Reset times are local."].filter(t => t !== "").join(" ")
        visible: full.claudeSectionVisible || full.codexSectionVisible
        font: Kirigami.Theme.smallFont
        wrapMode: Text.WordWrap
        opacity: 0.6
    }
}
