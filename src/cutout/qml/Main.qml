pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import Cutout

ApplicationWindow {
    id: root

    required property SessionViewModel session
    // While the key O or the button is held. Every way to lose the focus ends it, because the
    // release may then go to another window or a dialog.
    property bool showsOriginal: false

    width: 960
    height: 640
    minimumWidth: 560
    minimumHeight: 320
    visible: true
    title: app.title
    // Only macOS has a menu bar outside the window. Its file dialogs need this menu for Cmd+A.
    menuBar: MenuBar {
        visible: Qt.platform.pluginName === "cocoa"

        Menu {
            title: qsTr("Edit")

            // Qt connects it to the command of macOS by this text.
            Action {
                text: qsTr("Select All")
                shortcut: StandardKey.SelectAll
            }
        }
    }
    onClosing: close => close.accepted = exportFlow.confirmClosing()

    AppViewModel {
        id: app
    }

    BackgroundModel {
        id: backgroundModel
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
        id: openFolderAction

        text: qsTr("Open folder")
        shortcut: "Ctrl+Shift+O"
        onTriggered: openFolderDialog.open()
    }

    Action {
        id: clearAction

        text: qsTr("Clear list")
        enabled: root.session.count > 0 && !root.session.exporter.active
        onTriggered: clearDialog.open()
    }

    Action {
        id: aboutAction

        text: qsTr("About")
        onTriggered: aboutDialog.open()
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

    Shortcut {
        id: backgroundShortcut

        sequence: "B"
        // Holding the key would make the photo flash.
        autoRepeat: false
        onActivated: backgroundModel.next()
    }

    FreshDialog {
        id: openDialog

        sourceComponent: FileDialog {
            title: qsTr("Open photos")
            fileMode: FileDialog.OpenFiles
            nameFilters: [qsTr("Photos (%1)").arg(root.session.filePatterns), qsTr("All files (*)")]
            onAccepted: root.session.open(selectedFiles)
            Component.onCompleted: currentFolder = root.session.photoFolder
        }
    }

    FreshDialog {
        id: openFolderDialog

        sourceComponent: FolderDialog {
            title: qsTr("Open all photos in a folder")
            onAccepted: root.session.open([selectedFolder])
            Component.onCompleted: currentFolder = root.session.photoFolder
        }
    }

    ClearDialog {
        id: clearDialog

        // Not in the dialog, because it has no parent until it opens
        width: Math.min(400, root.width - 32)
        count: root.session.count
        onAccepted: root.session.clear()
    }

    AboutDialog {
        id: aboutDialog

        width: Math.min(640, root.width - 32)
        maximumHeight: root.height - 32
        title: app.title
        source: app.modelPage
        markdown: app.modelLicense
    }

    // Gets the keys that the focused control does not use. A Shortcut would not report the release.
    FocusScope {
        anchors.fill: parent
        focus: true
        // Also false while another window is active
        onActiveFocusChanged: {
            if (!activeFocus)
                root.showsOriginal = false;
        }
        Keys.onPressed: event => {
            event.accepted = event.key === Qt.Key_O && event.modifiers === Qt.NoModifier;
            if (event.accepted && !event.isAutoRepeat)
                root.showsOriginal = true;
        }
        Keys.onReleased: event => {
            event.accepted = event.key === Qt.Key_O;
            if (event.accepted && !event.isAutoRepeat)
                root.showsOriginal = false;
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

                ActionButton {
                    action: openFolderAction
                    shortcutText: app.shortcutText(openFolderAction.shortcut)
                }

                Button {
                    action: clearAction
                }

                Item {
                    Layout.fillWidth: true
                }

                Button {
                    action: aboutAction
                }

                ActionButton {
                    action: exportFlow.action
                    shortcutText: app.shortcutText(exportFlow.action.shortcut)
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
                            originalTiles: root.session.originalTiles
                            cutoutTiles: root.session.cutoutTiles
                            background: backgroundModel.current
                            showsOriginal: root.showsOriginal
                            Accessible.role: Accessible.Graphic
                            Accessible.name: showsCutout ? qsTr("Cutout of %1").arg(root.session.currentName) : qsTr("Photo %1").arg(root.session.currentName)
                        }

                        // In the middle, or at the bottom if there is an image to look at
                        PhotoMessage {
                            id: photoMessage

                            anchors.horizontalCenter: parent.horizontalCenter
                            y: root.session.hasImage ? parent.height - height - 16 : (parent.height - height) / 2
                            width: Math.min(implicitWidth, parent.width - 32)
                            session: root.session
                            onModelRequested: modelFlow.offer()
                        }
                    }

                    // The background and the view, below each other in a small window
                    GridLayout {
                        id: viewBar

                        Layout.fillWidth: true
                        Layout.margins: 8
                        columns: backgroundLabel.implicitWidth + backgroundButtons.implicitWidth + viewButtons.implicitWidth + 2 * columnSpacing <= width ? 3 : 1

                        Label {
                            id: backgroundLabel

                            visible: viewBar.columns > 1
                            text: qsTr("Background")
                            Accessible.ignored: true
                        }

                        RowLayout {
                            id: backgroundButtons

                            BackgroundButton {
                                text: qsTr("Checkered")
                                choice: BackgroundModel.Checkerboard
                                model: backgroundModel
                                shortcutText: app.shortcutText(backgroundShortcut.sequence)
                            }

                            BackgroundButton {
                                text: qsTr("White")
                                choice: BackgroundModel.White
                                model: backgroundModel
                                shortcutText: app.shortcutText(backgroundShortcut.sequence)
                            }

                            BackgroundButton {
                                text: qsTr("Black")
                                choice: BackgroundModel.Black
                                model: backgroundModel
                                shortcutText: app.shortcutText(backgroundShortcut.sequence)
                            }

                            Item {
                                Layout.fillWidth: true
                            }
                        }

                        RowLayout {
                            id: viewButtons

                            Layout.alignment: Qt.AlignRight

                            ActionButton {
                                Layout.fillWidth: true
                                Layout.maximumWidth: implicitWidth
                                Layout.minimumWidth: implicitContentWidth + leftPadding + rightPadding
                                text: qsTr("Show original")
                                shortcutText: qsTr("hold %1").arg(app.shortcutText("O"))
                                // It stays enabled while it is held, also if the next photo has no cutout.
                                enabled: root.session.hasCutout || root.showsOriginal
                                down: root.showsOriginal
                                onPressedChanged: root.showsOriginal = pressed
                            }

                            ActionButton {
                                Layout.fillWidth: true
                                Layout.maximumWidth: implicitWidth
                                Layout.minimumWidth: implicitContentWidth + leftPadding + rightPadding
                                action: fitAction
                                shortcutText: app.shortcutText(fitAction.shortcut)
                            }

                            ActionButton {
                                Layout.fillWidth: true
                                Layout.maximumWidth: implicitWidth
                                Layout.minimumWidth: implicitContentWidth + leftPadding + rightPadding
                                action: actualSizeAction
                                shortcutText: app.shortcutText(actualSizeAction.shortcut)
                            }
                        }
                    }
                }
            }

            // The progress goes below the photos in a small window
            GridLayout {
                id: statusLine

                Layout.fillWidth: true
                Layout.margins: 8
                columns: photoStatus.implicitWidth + columnSpacing + Math.max(exportStatus.implicitWidth, modelStatus.implicitWidth) <= width ? 2 : 1

                RowLayout {
                    id: photoStatus

                    Layout.fillWidth: true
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
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        visible: text !== ""
                        text: {
                            const parts = [];
                            if (root.session.addedCount > 0)
                                parts.push(qsTr("Added: %1").arg(root.session.addedCount));
                            if (root.session.knownCount > 0)
                                parts.push(qsTr("Already in the list: %1").arg(root.session.knownCount));
                            if (root.session.emptyFolderCount > 0)
                                parts.push(qsTr("Folders without readable photos: %1").arg(root.session.emptyFolderCount));
                            if (root.session.refusedCount > 0)
                                parts.push(qsTr("Not opened, because they are not files on this computer: %1").arg(root.session.refusedCount));
                            return parts.join(". ");
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignRight
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                        // Stays visible when it is empty, because it fills the line
                        text: photoMessage.omitsModelProblem ? qsTr("! %1").arg(root.session.modelProblem) : ""
                    }
                }

                ExportStatus {
                    id: exportStatus

                    exporter: root.session.exporter
                }

                // Never at the same time as an export, which needs the model
                ModelStatus {
                    id: modelStatus

                    model: root.session.model
                }
            }
        }
    }

    ExportFlow {
        id: exportFlow

        anchors.fill: parent
        exporter: root.session.exporter
        onClosingConfirmed: root.close()
    }

    ModelFlow {
        id: modelFlow

        anchors.fill: parent
        model: root.session.model
        source: app.modelPage
        markdown: app.modelLicense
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
