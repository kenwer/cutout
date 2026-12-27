import QtQuick
import QtQuick.Controls.Basic

// Asks before the window is closed during an export
Dialog {
    id: root

    anchors.centerIn: parent
    modal: true
    title: qsTr("Stop the export?")
    onOpened: continueButton.takeFocus()

    contentItem: Label {
        wrapMode: Text.Wrap
        text: qsTr("The export is not finished. If you close the window, the remaining photos are not exported. Finished PNGs stay in the folder.")
    }

    footer: DialogButtonBox {
        DialogButton {
            id: continueButton

            text: qsTr("Continue export")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }

        DialogButton {
            text: qsTr("Stop and close")
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
    }
}
