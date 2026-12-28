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

    function choose(button: RadioButton): void {
        button.checked = true;
        button.forceActiveFocus(Qt.TabFocusReason);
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
            id: folderRow

            spacing: 8

            HoverHandler {
                id: folderHover
            }

            // Not the attached one, which would be wider than the window for a long path
            ToolTip {
                id: pathTip

                visible: root.exporter.folder !== "" && (folderHover.hovered || folderButton.visualFocus) && !folderButton.pressed
                delay: Application.styleHints.mousePressAndHoldInterval
                text: root.exporter.folder
                x: (folderRow.width - width) / 2
                width: Math.min(implicitWidth, folderRow.width)
            }

            // Otherwise a folder with a name like <b> would be shown as formatted text.
            Binding {
                target: pathTip.contentItem
                property: "textFormat"
                value: Text.PlainText
            }

            Label {
                Layout.fillWidth: true
                text: root.exporter.folderName ? root.exporter.folderName : qsTr("No folder chosen")
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                Accessible.name: qsTr("Folder: %1").arg(text)
                Accessible.description: root.exporter.folder
            }

            DialogButton {
                id: folderButton

                text: qsTr("Choose folder...")
                Accessible.description: root.exporter.folder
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
            // Qt has no arrow keys for radio buttons.
            Keys.onDownPressed: root.choose(fullButton)
        }

        RadioButton {
            id: fullButton

            text: qsTr("Keep the full dimensions of the photo")
            Keys.onUpPressed: root.choose(cropButton)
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
