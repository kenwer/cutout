import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import Cutout

ApplicationWindow {
    id: root

    width: 960
    height: 640
    minimumWidth: 480
    minimumHeight: 320
    visible: true
    title: app.title

    AppViewModel {
        id: app
    }

    PhotoViewModel {
        id: photo
    }

    ViewTransformModel {
        id: photoView

        photoSize: photo.photoSize
    }

    Action {
        id: openAction

        text: qsTr("Open")
        shortcut: "Ctrl+O"
        onTriggered: openDialog.open()
    }

    Action {
        id: fitAction

        text: qsTr("Fit")
        shortcut: "Ctrl+0"
        enabled: photo.state === PhotoViewModel.Ready
        onTriggered: photoView.fit()
    }

    Action {
        id: actualSizeAction

        text: qsTr("100%")
        shortcut: "Ctrl+1"
        enabled: photo.state === PhotoViewModel.Ready
        onTriggered: photoView.showActualSize()
    }

    FileDialog {
        id: openDialog

        title: qsTr("Open photo")
        nameFilters: [qsTr("Photos (%1)").arg(photo.filePatterns), qsTr("All files (*)")]
        onAccepted: photo.open(selectedFile)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.margins: 8

            ActionButton {
                action: openAction
                shortcutText: app.shortcutText(openAction.shortcut)
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: root.palette.mid

            PhotoCanvas {
                anchors.fill: parent
                visible: photo.state === PhotoViewModel.Ready
                view: photoView
                tiles: photo.tiles
                Accessible.role: Accessible.Graphic
                Accessible.name: qsTr("Photo %1").arg(photo.name)
            }

            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 32
                visible: photo.state !== PhotoViewModel.Ready

                BusyIndicator {
                    Layout.alignment: Qt.AlignHCenter
                    visible: photo.state === PhotoViewModel.Loading
                    Accessible.name: qsTr("Loading")
                }

                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    text: {
                        switch (photo.state) {
                        case PhotoViewModel.Loading:
                            return qsTr("Loading %1").arg(photo.name);
                        case PhotoViewModel.Failed:
                            return qsTr("%1 cannot be opened.\n%2.").arg(photo.name).arg(photo.error);
                        default:
                            return qsTr("Drop a photo here, or open one.");
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.margins: 8

            Item {
                Layout.fillWidth: true
            }

            ActionButton {
                action: fitAction
                shortcutText: app.shortcutText(fitAction.shortcut)
            }

            ActionButton {
                action: actualSizeAction
                shortcutText: app.shortcutText(actualSizeAction.shortcut)
            }
        }
    }

    DropArea {
        id: dropArea

        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: drop => photo.open(drop.urls[0])

        Rectangle {
            anchors.fill: parent
            visible: dropArea.containsDrag
            color: "transparent"
            border.color: root.palette.highlight
            border.width: 3
        }
    }
}
