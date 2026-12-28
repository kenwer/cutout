import QtQuick
import QtQuick.Controls
import Cutout

// Asks once what happens to all existing files, before anything is written
AppDialog {
    id: root

    required property ExportViewModel exporter

    // A click next to the dialog would cancel the export by accident.
    closePolicy: Popup.CloseOnEscape
    title: qsTr("Replace existing files?")
    onAccepted: exporter.answer(true)
    onOpened: cancelButton.takeFocus()
    // Also after Escape. An answer has already ended the question.
    onClosed: {
        if (exporter.asking)
            exporter.cancel();
    }

    contentItem: Label {
        wrapMode: Text.Wrap
        text: qsTr("Files in the folder that have the name of a cutout: %1 of %2. Keeping both gives the new files a number.").arg(root.exporter.existingCount).arg(root.exporter.totalCount)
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
            text: qsTr("Keep both")
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: root.exporter.answer(false)
        }

        DialogButton {
            text: qsTr("Replace")
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
    }
}
