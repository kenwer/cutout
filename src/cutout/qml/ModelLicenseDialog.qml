import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Shows the licenses of the cutout model, which the user has to accept
Dialog {
    id: root

    required property string markdown
    required property real maximumHeight

    anchors.centerIn: parent
    height: Math.min(implicitHeight, maximumHeight)
    modal: true
    title: qsTr("License of the cutout model")
    onOpened: licenseText.takeFocus()

    contentItem: ColumnLayout {
        spacing: 8

        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("You can only use the model if you accept both licenses. The DINOv3 License forbids some uses, such as military ones.")
        }

        LicenseText {
            id: licenseText

            Layout.fillWidth: true
            Layout.fillHeight: true
            markdown: root.markdown
        }
    }

    footer: DialogButtonBox {
        DialogButton {
            text: qsTr("Decline")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }

        DialogButton {
            text: qsTr("I accept")
            DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
        }
    }
}
