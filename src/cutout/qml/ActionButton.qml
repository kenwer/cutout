import QtQuick
import QtQuick.Controls.Basic

// A button for an Action, with its shortcut in the tooltip
Button {
    id: root

    required property string shortcutText

    Accessible.description: shortcutText
    ToolTip.visible: hovered || visualFocus
    ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
    ToolTip.text: qsTr("%1 (%2)").arg(text).arg(shortcutText)
}
