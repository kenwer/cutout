import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A button of the toolbar, with its shortcut in the tooltip
Button {
    id: root

    required property string shortcutText

    // Some styles make it wider than its text, which it gives up in a small window.
    Layout.fillWidth: true
    Layout.maximumWidth: implicitWidth
    Layout.minimumWidth: implicitContentWidth + leftPadding + rightPadding
    Accessible.description: shortcutText
    // Not while it is pressed, because it covers the edge of the photo
    ToolTip.visible: (hovered || visualFocus) && !pressed
    ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
    ToolTip.text: qsTr("%1 (%2)").arg(text).arg(shortcutText)
}
