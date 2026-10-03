// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// One plan limit window in the popup: name and percentage, a bar, when it resets.
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

import "format.js" as Fmt

ColumnLayout {
    id: row

    property string label
    property var limit: null
    property real now: 0
    property real warnAt: 70
    property real criticalAt: 90
    property bool stale: false

    readonly property bool reset: Fmt.isReset(limit, now)
    readonly property string level: stale ? "none" : Fmt.level(limit, now, warnAt, criticalAt)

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
        font: Kirigami.Theme.smallFont
        opacity: 0.7
        elide: Text.ElideRight
    }
}
