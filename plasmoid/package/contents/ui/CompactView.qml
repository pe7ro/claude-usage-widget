// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// The panel part: the usage of the limit picked in the popup large, the time left until it
// resets small beneath it, stacked the way the digital clock stacks time over date. It names
// the service with Codex in use, and the window unless it's the 5-hour one ("Codex 7d"): on the
// bottom line in a horizontal panel, on a line of its own in a vertical one.
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

import "format.js" as Fmt

MouseArea {
    id: compact

    property var limit: null
    property real now: 0
    property bool failed: false
    property bool stale: false
    property string service: "Claude"
    property bool showService: false  // only with Codex in use: Claude alone looks as it always has
    property string windowTag: ""  // Fmt.windowTag: "" for the 5-hour window, "7d", "spend"
    property string unavailableText: ""
    property real warnAt: 70
    property real criticalAt: 90
    property bool dotEnabled: false  // the setting: room for the badge is kept even while it's hidden
    // Sessions that need the user, and finished ones; both less those marked seen.
    property int needsYou: 0
    property int finished: 0
    signal activated()

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property var lines: failed ? ({ top: "!", bottom: "error" }) : Fmt.compactLines(limit, now)
    readonly property string level: stale ? "none" : failed ? "critical" : Fmt.level(limit, now, warnAt, criticalAt)
    readonly property string status: stale ? "stale" : unavailableText ? unavailableText : lines.bottom
    readonly property string metricName: [showService ? service : "", windowTag].filter(t => t !== "").join(" ")
    readonly property string bottomText: [vertical ? "" : metricName, status].filter(t => t !== "").join(" · ")

    // Font sizes follow the panel's thickness; in a vertical panel, its width.
    readonly property int topSize: Math.max(9, Math.round(vertical ? width / 3.2 : height * 0.5))
    readonly property int bottomSize: Math.max(8, Math.round(vertical ? width / 5 : height * 0.3))
    readonly property int badgeSize: Math.max(11, Math.round(bottomSize * 1.1))
    // In a horizontal panel the badge gets a strip of its own, so it never covers "100%". Only
    // "9+" is wider, and reaches into the text's margin.
    readonly property int dotRoom: dotEnabled && !vertical ? badgeSize : 0
    // One badge: the finished sessions show only while none needs the user.
    readonly property int badgeCount: needsYou > 0 ? needsYou : finished
    readonly property color badgeColor: needsYou > 0 ? Kirigami.Theme.neutralTextColor
                                                     : Qt.darker(Kirigami.Theme.positiveTextColor, 1.2)

    // As wide as the widest text it will ever show, so the panel doesn't shift as digits change.
    readonly property real contentWidth: Math.ceil(Math.max(topWidest.width, bottomWidest.width,
                                                            top.implicitWidth, bottom.implicitWidth))

    Layout.minimumWidth: vertical ? -1 : contentWidth + Kirigami.Units.smallSpacing * 2 + dotRoom
    Layout.preferredWidth: Layout.minimumWidth
    Layout.maximumWidth: vertical ? -1 : Layout.minimumWidth
    Layout.minimumHeight: vertical ? column.implicitHeight + Kirigami.Units.smallSpacing * 2 : -1
    Layout.preferredHeight: Layout.minimumHeight

    hoverEnabled: true
    onClicked: activated()

    TextMetrics { id: topWidest; font: top.font; text: "100%" }
    TextMetrics {
        id: bottomWidest
        font: bottom.font
        text: [compact.vertical ? "" : compact.metricName,
               compact.windowTag === "7d" || compact.windowTag === "Fable" ? "6d 23h" : "4h 59m"].filter(t => t !== "").join(" · ")
    }

    // A badge in the top-right corner: how many sessions need you (amber), or else how many are
    // finished (the green of their bars in the popup).
    Rectangle {
        visible: compact.dotEnabled && compact.badgeCount > 0
        height: compact.badgeSize
        width: Math.max(height, badgeText.implicitWidth + Math.round(height * 0.4))
        radius: height / 2
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: Math.round(Kirigami.Units.smallSpacing / 2)
        color: compact.badgeColor

        Text {
            id: badgeText
            anchors.centerIn: parent
            text: Fmt.badgeText(compact.badgeCount)
            font.pixelSize: Math.round(compact.badgeSize * 0.72)
            font.bold: true
            font.features: ({ "tnum": 1 })
            // Whichever of black and white stands out on the color scheme's amber or green.
            color: 0.299 * compact.badgeColor.r + 0.587 * compact.badgeColor.g + 0.114 * compact.badgeColor.b > 0.5
                   ? "black" : "white"
        }
    }

    ColumnLayout {
        id: column
        anchors.centerIn: parent
        anchors.horizontalCenterOffset: -compact.dotRoom / 2
        spacing: 0

        PlasmaComponents.Label {
            id: top
            Layout.alignment: Qt.AlignHCenter
            text: compact.lines.top
            font.pixelSize: compact.topSize
            font.weight: Font.DemiBold
            font.features: ({ "tnum": 1 })
            lineHeightMode: Text.FixedHeight
            lineHeight: compact.topSize
            topPadding: 0
            bottomPadding: 0
            color: compact.level === "critical" ? Kirigami.Theme.negativeTextColor
                 : compact.level === "warn" ? Kirigami.Theme.neutralTextColor
                 : Kirigami.Theme.textColor
            opacity: compact.level === "none" ? 0.6 : 1
        }

        PlasmaComponents.Label {
            id: bottom
            Layout.alignment: Qt.AlignHCenter
            // A vertical panel's width is fixed: a word like "unavailable" shrinks to fit it.
            Layout.maximumWidth: compact.vertical ? compact.width - Kirigami.Units.smallSpacing : -1
            fontSizeMode: compact.vertical ? Text.HorizontalFit : Text.FixedSize
            minimumPixelSize: 6
            text: compact.bottomText
            font.pixelSize: compact.bottomSize
            font.features: ({ "tnum": 1 })
            lineHeightMode: Text.FixedHeight
            lineHeight: Math.round(compact.bottomSize * 1.1)
            topPadding: 0
            bottomPadding: 0
            opacity: 0.75
        }

        PlasmaComponents.Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.maximumWidth: bottom.Layout.maximumWidth
            visible: compact.metricName !== "" && compact.vertical
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: 6
            text: compact.metricName
            font.pixelSize: compact.bottomSize
            lineHeightMode: Text.FixedHeight
            lineHeight: Math.round(compact.bottomSize * 1.1)
            topPadding: 0
            bottomPadding: 0
            opacity: 0.75
        }
    }
}
