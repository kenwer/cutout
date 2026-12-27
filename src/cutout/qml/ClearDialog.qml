import QtQuick
import QtQuick.Controls.Basic

// Asks before all photos are removed from the list
Dialog {
    id: root

    required property int count

    anchors.centerIn: parent
    modal: true
    title: qsTr("Clear the list?")
    onOpened: cancelButton.forceActiveFocus(Qt.TabFocusReason)

    contentItem: Label {
        wrapMode: Text.Wrap
        text: qsTr("This removes all photos (%1) from the list, and their cutouts are lost. The files are not deleted.").arg(root.count)
    }

    footer: DialogButtonBox {
        Button {
            id: cancelButton

            text: qsTr("Cancel")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            Keys.onReturnPressed: click()
            Keys.onEnterPressed: click()
        }

        Button {
            text: qsTr("Clear list")
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            Keys.onReturnPressed: click()
            Keys.onEnterPressed: click()
        }
    }
}
