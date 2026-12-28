import QtQuick
import QtQuick.Controls

// Names the app and the cutout model with its source and licenses
AppDialog {
    id: root

    required property string source
    required property string markdown
    required property real maximumHeight
    readonly property string introduction: [qsTr("Cutout is free software under the AGPL-3.0-or-later license. The cutout model is a separate work with its own licenses, which are shown below."), qsTr("Model: BiRefNet-V2-DIS5K by Peng Zheng, under the MIT License and the DINOv3 License"), qsTr("Source: %1").arg(source), qsTr("**Built with DINOv3.** Publications of research that used the model must acknowledge DINOv3.")].join("\n\n")

    height: Math.min(implicitHeight, maximumHeight)
    onOpened: closeButton.takeFocus()

    header: Row {
        padding: 16
        bottomPadding: 0
        spacing: 12

        Image {
            id: icon

            width: 48
            height: 48
            source: "icon.svg"
            sourceSize: Qt.size(width * Screen.devicePixelRatio, height * Screen.devicePixelRatio)
            Accessible.ignored: true
        }

        Label {
            height: icon.height
            verticalAlignment: Text.AlignVCenter
            text: root.title
            font.bold: true
        }
    }

    // One text, so that all of it can be scrolled in a small window
    contentItem: LicenseText {
        id: licenseText

        name: qsTr("About Cutout and the cutout model")
        markdown: [root.introduction, root.markdown].join("\n\n---\n\n")
    }

    footer: DialogButtonBox {
        padding: 16
        topPadding: 0
        // The keys that the button does not use scroll the text, without a click on it first.
        Keys.forwardTo: licenseText.keyTarget

        DialogButton {
            id: closeButton

            text: qsTr("Close")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
