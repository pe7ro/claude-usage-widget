// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// One plan limit window in the popup: name and percentage, a bar, when it resets. Click it to
// show it in the panel; the one shown there has an accent background.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

import "format.js" as Fmt

// A MouseArea around the column, not inside it, as in SessionRow.qml.
MouseArea {
    id: row

    property string label
    property var limit: null
    property real now: 0
    property real warnAt: 70
    property real criticalAt: 90
    property bool stale: false
    property bool selected: false  // the panel figure
    property bool pickable: true   // false: a row that only shows, with no place in the panel
    property string note: ""       // added to the line below the bar
    signal picked()

    readonly property bool reset: Fmt.isReset(limit, now)
    readonly property string level: stale ? "none" : Fmt.level(limit, now, warnAt, criticalAt)
    readonly property color highlight: Kirigami.Theme.highlightColor
    // Around the content always, so it stays put when the row is picked.
    readonly property int padding: Kirigami.Units.smallSpacing

    implicitHeight: column.implicitHeight + padding * 2
    hoverEnabled: pickable
    cursorShape: selected || !pickable ? Qt.ArrowCursor : Qt.PointingHandCursor
    onClicked: if (pickable && !selected) picked()

    QQC2.ToolTip.visible: pickable && !selected && containsMouse
    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
    QQC2.ToolTip.text: "Click to show in the panel"

    Rectangle {
        anchors.fill: parent
        visible: row.selected || row.containsMouse
        radius: Kirigami.Units.smallSpacing
        color: Qt.rgba(row.highlight.r, row.highlight.g, row.highlight.b, row.selected ? 0.3 : 0.12)
    }

    ColumnLayout {
        id: column
        anchors.fill: parent
        anchors.margins: row.padding
        spacing: Math.round(Kirigami.Units.smallSpacing / 2)

        RowLayout {
            Layout.fillWidth: true

            PlasmaComponents.Label {
                text: row.label
                font.bold: true
            }
            Item { Layout.fillWidth: true }
            PercentLabel {
                text: Fmt.limitValue(row.limit, row.now)
                level: row.level
                opacity: row.stale ? 0.6 : 1
            }
        }

        Bar {
            Layout.fillWidth: true
            value: row.limit && !row.reset ? row.limit.used_percentage : 0
            fillColor: row.stale ? Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g,
                                          Kirigami.Theme.textColor.b, 0.45) : Kirigami.Theme.highlightColor
        }

        PlasmaComponents.Label {
            Layout.fillWidth: true
            text: (row.stale ? "stale · " : "") + Fmt.limitDetail(row.limit, row.now)
                  + (row.note ? " · " + row.note : "")
            font: Kirigami.Theme.smallFont
            opacity: 0.7
            elide: Text.ElideRight
        }
    }
}
