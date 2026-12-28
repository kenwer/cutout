import QtQuick
import QtQuick.Controls
import Cutout

// Asks once what happens to all existing files, before anything is written
AppDialog {
    id: root

    required property ExportViewModel exporter

    readonly property string existingText: {
        const existing = exporter.existingCount;
        const total = exporter.totalCount;
        if (total === 1)
            return qsTr("The PNG already exists in this folder.");
        if (existing === total)
            return qsTr("All %1 PNGs already exist in this folder.").arg(total);
        if (existing === 1)
            return qsTr("1 of the %1 PNGs already exists in this folder.").arg(total);
        return qsTr("%1 of the %2 PNGs already exist in this folder.").arg(existing).arg(total);
    }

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
        text: qsTr("%1 Keeping both gives the new files a number.").arg(root.existingText)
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
