import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Cutout

// Offers to get the cutout model, also again after a problem
Dialog {
    id: root

    required property ModelViewModel model
    required property string source

    signal downloadChosen
    signal fileChosen

    anchors.centerIn: parent
    modal: true
    title: qsTr("Get the cutout model")
    onOpened: downloadButton.takeFocus()

    contentItem: ColumnLayout {
        spacing: 8

        Label {
            Layout.fillWidth: true
            visible: root.model.problem !== ""
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.bold: true
            text: qsTr("! That did not work. %1.").arg(root.model.problem)
        }

        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("Cutout needs an AI model to find the object in a photo. It is not part of the app and has to be downloaded once (%1 GB). Nothing about you or your photos is sent.").arg((root.model.size / 1e9).toFixed(2))
        }

        Label {
            Layout.fillWidth: true
            wrapMode: Text.WrapAnywhere
            textFormat: Text.PlainText
            text: qsTr("Source: %1").arg(root.source)
        }

        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("Built with DINOv3. If you publish research that used the model, you must acknowledge DINOv3.")
        }
    }

    footer: DialogButtonBox {
        DialogButton {
            text: qsTr("Not now")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }

        DialogButton {
            text: qsTr("Choose file...")
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                root.close();
                root.fileChosen();
            }
        }

        DialogButton {
            id: downloadButton

            text: root.model.problem ? qsTr("Download again") : qsTr("Download")
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                root.close();
                root.downloadChosen();
            }
        }
    }
}
