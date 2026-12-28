import QtQuick
import QtQuick.Controls

// Asks before the window is closed during an export
AppDialog {
    id: root

    title: qsTr("Stop the export?")
    onOpened: continueButton.takeFocus()

    contentItem: Label {
        wrapMode: Text.Wrap
        text: qsTr("The export is not finished. If you close the window, the remaining photos are not exported. Finished PNGs stay in the folder.")
    }

    footer: DialogButtonBox {
        padding: 16
        topPadding: 0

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
