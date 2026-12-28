import QtQuick
import QtQuick.Controls

// Asks before all photos are removed from the list
AppDialog {
    id: root

    required property int count

    title: qsTr("Clear the list?")
    onOpened: cancelButton.takeFocus()

    contentItem: Label {
        wrapMode: Text.Wrap
        text: qsTr("This removes all photos (%1) from the list, and their cutouts are lost. The files are not deleted.").arg(root.count)
    }

    footer: DialogButtonBox {
        padding: 16
        topPadding: 0

        DialogButton {
            id: cancelButton

            text: qsTr("Cancel")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }

        DialogButton {
            text: qsTr("Clear list")
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
    }
}
