pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import Cutout

ApplicationWindow {
    id: root

    required property SessionViewModel session

    width: 960
    height: 640
    minimumWidth: 480
    minimumHeight: 320
    visible: true
    title: app.title

    AppViewModel {
        id: app
    }

    ViewTransformModel {
        id: photoView

        photoSize: root.session.photoSize
    }

    Action {
        id: openAction

        text: qsTr("Open")
        shortcut: "Ctrl+O"
        onTriggered: openDialog.open()
    }

    Action {
        id: clearAction

        text: qsTr("Clear list")
        enabled: root.session.count > 0
        onTriggered: clearDialog.open()
    }

    // The keys work wherever the focus is, so the list itself does not handle them.
    Action {
        shortcut: "Up"
        enabled: root.session.count > 0
        onTriggered: root.session.step(-1)
    }

    Action {
        shortcut: "Down"
        enabled: root.session.count > 0
        onTriggered: root.session.step(1)
    }

    Action {
        id: nextFailedAction

        text: qsTr("%1 failed").arg(root.session.failedCount)
        enabled: root.session.failedCount > 0
        onTriggered: root.session.selectNextFailed()
    }

    Action {
        id: fitAction

        text: qsTr("Fit")
        shortcut: "Ctrl+0"
        enabled: root.session.hasImage
        onTriggered: photoView.fit()
    }

    Action {
        id: actualSizeAction

        text: qsTr("100%")
        shortcut: "Ctrl+1"
        enabled: root.session.hasImage
        onTriggered: photoView.showActualSize()
    }

    FileDialog {
        id: openDialog

        title: qsTr("Open photos")
        fileMode: FileDialog.OpenFiles
        nameFilters: [qsTr("Photos (%1)").arg(root.session.filePatterns), qsTr("All files (*)")]
        onAccepted: root.session.open(selectedFiles)
    }

    ClearDialog {
        id: clearDialog

        // Not in the dialog, because it has no parent until it opens
        width: Math.min(400, root.width - 32)
        count: root.session.count
        onAccepted: root.session.clear()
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

            Button {
                action: clearAction
            }
        }

        RowLayout {
            spacing: 0

            ListView {
                id: photoList

                Layout.preferredWidth: Math.min(260, root.width * 0.4)
                Layout.fillHeight: true
                clip: true
                model: root.session.photos
                currentIndex: root.session.currentIndex
                keyNavigationEnabled: false
                highlightMoveDuration: 0
                boundsBehavior: Flickable.StopAtBounds
                Accessible.role: Accessible.List
                Accessible.name: qsTr("Photos")
                ScrollBar.vertical: ScrollBar {}

                delegate: PhotoRow {
                    required property int index

                    width: ListView.view.width
                    highlighted: ListView.isCurrentItem
                    onClicked: root.session.select(index)
                }
            }

            ColumnLayout {
                spacing: 0

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: root.palette.mid

                    PhotoCanvas {
                        anchors.fill: parent
                        visible: root.session.hasImage
                        view: photoView
                        tiles: root.session.tiles
                        checkered: root.session.showsCutout
                        Accessible.role: Accessible.Graphic
                        Accessible.name: checkered ? qsTr("Cutout of %1").arg(root.session.currentName) : qsTr("Photo %1").arg(root.session.currentName)
                    }

                    // In the middle, or at the bottom if there is an image to look at
                    PhotoMessage {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: root.session.hasImage ? parent.height - height - 16 : (parent.height - height) / 2
                        width: Math.min(implicitWidth, parent.width - 32)
                        session: root.session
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
        }

        RowLayout {
            Layout.margins: 8
            Layout.minimumHeight: nextFailedButton.implicitHeight

            Label {
                text: root.session.count ? qsTr("%1 of %2 ready").arg(root.session.readyCount).arg(root.session.count) : qsTr("No photos")
            }

            Button {
                id: nextFailedButton

                action: nextFailedAction
                visible: root.session.failedCount > 0
                Accessible.description: qsTr("Go to the next failed photo")
                ToolTip.visible: hovered || visualFocus
                ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
                ToolTip.text: qsTr("Go to the next failed photo")
            }

            Label {
                visible: root.session.refusedCount > 0
                text: qsTr("Not opened, because they are not files on this computer: %1").arg(root.session.refusedCount)
            }

            Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: root.session.modelProblem ? qsTr("! %1").arg(root.session.modelProblem) : ""
            }
        }
    }

    DropArea {
        id: dropArea

        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: drop => root.session.open(drop.urls)

        Rectangle {
            anchors.fill: parent
            visible: dropArea.containsDrag
            color: "transparent"
            border.color: root.palette.highlight
            border.width: 3
        }
    }
}
