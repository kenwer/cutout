import QtQuick
import QtQuick.Controls.Basic

// Names the app and the cutout model with its source and licenses
Dialog {
    id: root

    required property string source
    required property string markdown
    required property real maximumHeight
    readonly property string introduction: [qsTr("Cutout is free software under the AGPL-3.0-or-later license. The cutout model is a separate work with its own licenses, which are shown below."), qsTr("Model: BiRefNet-V2-DIS5K by Peng Zheng, under the MIT License and the DINOv3 License"), qsTr("Source: %1").arg(source), qsTr("**Built with DINOv3.** Publications of research that used the model must acknowledge DINOv3.")].join("\n\n")

    anchors.centerIn: parent
    height: Math.min(implicitHeight, maximumHeight)
    modal: true
    onOpened: closeButton.takeFocus()

    // One text, so that all of it can be scrolled in a small window
    contentItem: LicenseText {
        name: qsTr("About Cutout and the cutout model")
        markdown: [root.introduction, root.markdown].join("\n\n---\n\n")
    }

    footer: DialogButtonBox {
        DialogButton {
            id: closeButton

            text: qsTr("Close")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
