pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import Cutout

// Asks for the folder and the size of the PNGs
AppDialog {
    id: root

    required property ExportViewModel exporter

    // Give the focus to what the user needs next
    function takeFocus(): void {
        const button = exporter.folder ? exportButton : folderButton;
        button.takeFocus();
    }

    title: qsTr("Export all cutouts as PNG")
    onOpened: takeFocus()
    onAccepted: exporter.start(cropButton.checked)

    FreshDialog {
        id: folderDialog

        sourceComponent: FolderDialog {
            title: qsTr("Choose the folder for the PNGs")
            onAccepted: {
                root.exporter.chooseFolder(selectedFolder);
                root.takeFocus();
            }
            Component.onCompleted: currentFolder = root.exporter.folderUrl
        }
    }

    contentItem: ColumnLayout {
        spacing: 4

        RowLayout {
            spacing: 8

            Label {
                Layout.fillWidth: true
                text: root.exporter.folder ? root.exporter.folder : qsTr("No folder chosen")
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                Accessible.name: qsTr("Folder: %1").arg(text)
            }

            DialogButton {
                id: folderButton

                text: qsTr("Choose folder...")
                onClicked: folderDialog.open()
            }
        }

        Label {
            Layout.fillWidth: true
            visible: root.exporter.problem !== ""
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            text: qsTr("! The export could not start. %1.").arg(root.exporter.problem)
        }

        RadioButton {
            id: cropButton

            text: qsTr("Crop empty areas")
            checked: true
        }

        RadioButton {
            text: qsTr("Keep the full dimensions of the photo")
        }
    }

    footer: DialogButtonBox {
        padding: 16
        topPadding: 0

        DialogButton {
            text: qsTr("Cancel")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }

        DialogButton {
            id: exportButton

            text: qsTr("Export")
            enabled: root.exporter.folder !== ""
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
    }
}
