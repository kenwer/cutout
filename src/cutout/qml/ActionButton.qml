import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A button of the main window, with its shortcut in the tooltip if it has one
Button {
    id: root

    required property string shortcutText
    // For the tooltip and screen readers, if the text is only a sign
    property string name: text
    // Red while it can stop something that is running
    property bool stops: false
    // The macOS style draws the button smaller than the control.
    property bool hasSpaceAround: false

    // Some styles make it wider than its text, which it gives up in a small window. The macOS style draws
    // the button and its text off center then.
    Layout.fillWidth: true
    Layout.maximumWidth: implicitWidth
    Layout.minimumWidth: hasSpaceAround ? implicitWidth : implicitContentWidth + leftPadding + rightPadding
    Accessible.name: name
    Accessible.description: shortcutText
    // Not while it is pressed, because it covers the edge of the photo
    ToolTip.visible: shortcutText && (hovered || visualFocus) && !pressed
    ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
    ToolTip.text: qsTr("%1 (%2)").arg(name).arg(shortcutText)

    // Over the button of the style, because the macOS style does not allow another background
    Rectangle {
        z: 1
        anchors.fill: parent
        anchors.leftMargin: root.hasSpaceAround ? 7 : 0
        anchors.rightMargin: anchors.leftMargin
        anchors.topMargin: root.hasSpaceAround ? 5 : 0
        anchors.bottomMargin: root.hasSpaceAround ? 7 : 0
        visible: root.stops && root.enabled
        radius: 5
        color: root.down ? "#b71c1c" : root.hovered ? "#c62828" : "#d32f2f"

        Label {
            anchors.centerIn: parent
            text: root.text
            font: root.font
            color: "white"
            Accessible.ignored: true
        }
    }
}
