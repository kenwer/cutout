import QtQuick
import QtQuick.Controls.Basic
import Cutout

// Chooses one of the backgrounds. The mark of a radio button shows the choice without color.
RadioButton {
    id: root

    required property BackgroundModel model
    // A BackgroundModel.Choice
    required property int choice
    // Goes to the next background
    required property string shortcutText

    leftPadding: 0
    spacing: 4
    checked: model.current === choice
    onClicked: model.current = choice
    Accessible.name: qsTr("%1 background").arg(text)
    Accessible.description: ToolTip.text
    ToolTip.visible: hovered || visualFocus
    ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
    ToolTip.text: qsTr("Next background (%1)").arg(shortcutText)
}
