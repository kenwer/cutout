import QtQuick
import QtQuick.Controls.Basic
import Cutout

// Asks once what happens to all existing files, before anything is written
Dialog {
    id: root

    required property ExportViewModel exporter

    anchors.centerIn: parent
    modal: true
    // A click next to the dialog would cancel the export by accident.
    closePolicy: Popup.CloseOnEscape
    title: qsTr("Replace existing files?")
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
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: root.exporter.answer(true)
        }
    }
}
