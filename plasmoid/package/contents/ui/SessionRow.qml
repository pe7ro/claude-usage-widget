// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// One Claude Code session in the popup: which one, how much of its context is used, and (the
// bar's color) whether it is working, needs you, is ready for your next prompt, or was closed.
// A session that needs you or is finished can be clicked: marked seen, it no longer counts in the
// panel.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

import "format.js" as Fmt

// The root is a MouseArea around the column rather than a MouseArea inside it: a layout would
// lay a MouseArea child out as one of its rows.
MouseArea {
    id: row

    property var session
    property real now: 0
    property real warnAt: 70
    property real criticalAt: 90
    property bool showActivity: true
    property bool seen: false
    signal toggled(string key)

    readonly property var ctx: session && session.context ? session.context : ({})
    readonly property string activity: Fmt.activityLevel(session, showActivity)
    readonly property bool clickable: showActivity && Fmt.canMarkSeen(session)
    readonly property color textColor: Kirigami.Theme.textColor
    readonly property color amber: Kirigami.Theme.neutralTextColor
    readonly property color green: Qt.darker(Kirigami.Theme.positiveTextColor, 1.2)
    readonly property color highlight: Kirigami.Theme.highlightColor

    implicitHeight: column.implicitHeight
    hoverEnabled: clickable
    acceptedButtons: clickable ? Qt.LeftButton : Qt.NoButton
    cursorShape: clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
    onClicked: toggled(Fmt.seenKey(session))

    QQC2.ToolTip.visible: clickable && containsMouse
    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
    QQC2.ToolTip.text: !seen ? "Click to mark as seen"
                     : activity === "needs_input" ? "Click to count it as needing you again"
                     : "Click to count it as finished again"

    Rectangle {
        anchors.fill: parent
        visible: row.clickable && row.containsMouse
        radius: Kirigami.Units.smallSpacing
        color: Qt.rgba(row.highlight.r, row.highlight.g, row.highlight.b, 0.12)
    }

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Math.round(Kirigami.Units.smallSpacing / 2)
        opacity: Fmt.dimmed(row.session, row.showActivity) ? 0.6 : 1

        RowLayout {
            Layout.fillWidth: true

            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: row.session.title
                font.bold: true
                elide: Text.ElideRight
            }
            PlasmaComponents.Label {
                text: row.session.model_short || row.session.model || ""
                opacity: 0.7
            }
            PlasmaComponents.Label {
                text: Fmt.sessionState(row.session, row.now, row.showActivity, row.seen)
                color: row.activity === "needs_input" ? row.amber : row.textColor
                opacity: row.activity === "needs_input" && !row.seen ? 1 : 0.7
            }
            PercentLabel {
                Layout.leftMargin: Kirigami.Units.smallSpacing
                text: Fmt.contextValue(row.ctx)
                level: Fmt.contextLevel(row.ctx, row.warnAt, row.criticalAt)
            }
        }

        PlasmaComponents.Label {
            Layout.fillWidth: true
            visible: row.activity === "needs_input"
            text: Fmt.needsYouLine(row.session)
            color: row.amber
            opacity: row.seen ? 0.6 : 1
            font: Kirigami.Theme.smallFont
            elide: Text.ElideRight
        }

        Bar {
            Layout.fillWidth: true
            value: row.ctx.used_percentage ?? 0
            fillColor: row.activity === "working" ? Kirigami.Theme.highlightColor
                     : row.activity === "needs_input" ? Qt.rgba(row.amber.r, row.amber.g, row.amber.b, row.seen ? 0.45 : 1)
                     : row.activity === "ready" ? Qt.rgba(row.green.r, row.green.g, row.green.b, row.seen ? 0.45 : 1)
                     : row.activity === "closed" ? Qt.rgba(row.textColor.r, row.textColor.g, row.textColor.b, 0.35)
                     : Kirigami.Theme.highlightColor
        }

        PlasmaComponents.Label {
            Layout.fillWidth: true
            text: Fmt.sessionDetail(row.session)
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            elide: Text.ElideMiddle
        }
    }
}
