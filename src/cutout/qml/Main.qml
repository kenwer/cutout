pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import Cutout

ApplicationWindow {
    id: root

    required property SessionViewModel session
    required property UpdateViewModel updates
    // While the key O or the button is held. Every way to lose the focus ends it, because the
    // release may then go to another window or a dialog.
    property bool holdsOriginal: false
    readonly property bool showsOriginal: holdsOriginal || keepOriginalAction.checked
    // The menus of macOS stay usable while a dialog is open, so the actions check this themselves.
    readonly property bool dialogIsOpen: addPhotosDialog.dialogIsOpen || addFolderDialog.dialogIsOpen || clearDialog.visible || aboutDialog.visible || exportFlow.dialogIsOpen || modelFlow.dialogIsOpen || updateFlow.dialogIsOpen

    // A menu cannot be held, so its command stays on until it is chosen again or a hold ends.
    function releaseOriginal(): void {
        holdsOriginal = false;
        keepOriginalAction.checked = false;
    }

    width: 960
    height: 640
    minimumWidth: 640
    // So that the photo is at least 240 high. FluentWinUI3 has a high menu bar and toolbar.
    minimumHeight: app.controlStyle === "FluentWinUI3" ? 430 : 400
    visible: true
    title: app.title
    menuBar: MainMenu {
        addPhotos: addPhotosAction
        addFolder: addFolderAction
        exportAll: exportFlow.action
        cancelExport: exportFlow.cancelAction
        reveal: revealAction
        copyName: copyNameAction
        clearList: clearAction
        keepOriginal: keepOriginalAction
        nextBackground: nextBackgroundAction
        zoomIn: zoomInAction
        zoomOut: zoomOutAction
        fit: fitAction
        actualSize: actualSizeAction
        previousPhoto: previousPhotoAction
        nextPhoto: nextPhotoAction
        nextFailed: nextFailedAction
        getModel: modelFlow.offerAction
        cancelModel: modelFlow.cancelAction
        checkForUpdates: updateFlow.checkAction
        checkAtStart: updateFlow.checkAtStartAction
        about: aboutAction
        backgrounds: backgroundModel
        blocked: root.dialogIsOpen
        onQuitRequested: root.close()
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
        id: addPhotosAction

        text: qsTr("Add photos...")
        shortcut: "Ctrl+O"
        enabled: !root.dialogIsOpen
        onTriggered: addPhotosDialog.open()
    }

    Action {
        id: addFolderAction

        text: qsTr("Add folder...")
        shortcut: "Ctrl+Shift+O"
        enabled: !root.dialogIsOpen
        onTriggered: addFolderDialog.open()
    }

    Action {
        id: revealAction

        text: {
            switch (Qt.platform.os) {
            case "osx":
                return qsTr("Reveal in Finder");
            case "windows":
                return qsTr("Show in Explorer");
            default:
                return qsTr("Show in file manager");
            }
        }
        enabled: !root.dialogIsOpen && root.session.count > 0
        onTriggered: root.session.revealCurrent()
    }

    Action {
        id: copyNameAction

        text: qsTr("Copy filename")
        enabled: !root.dialogIsOpen && root.session.count > 0
        onTriggered: root.session.copyCurrentName()
    }

    Action {
        id: clearAction

        text: qsTr("Clear list")
        enabled: !root.dialogIsOpen && root.session.count > 0 && !root.session.exporter.active
        onTriggered: clearDialog.open()
    }

    Action {
        id: aboutAction

        text: qsTr("About")
        enabled: !root.dialogIsOpen
        onTriggered: aboutDialog.open()
    }

    Action {
        id: previousPhotoAction

        text: qsTr("Previous photo (%1)").arg(app.shortcutText(previousPhotoShortcut.sequence))
        enabled: !root.dialogIsOpen && root.session.count > 0
        onTriggered: root.session.step(-1)
    }

    Action {
        id: nextPhotoAction

        text: qsTr("Next photo (%1)").arg(app.shortcutText(nextPhotoShortcut.sequence))
        enabled: !root.dialogIsOpen && root.session.count > 0
        onTriggered: root.session.step(1)
    }

    // The keys work wherever the focus is, so the list itself does not handle them. They are not in the
    // actions, because the menu bar of macOS keeps the keys of its commands from dialogs, even if the
    // commands are disabled.
    Shortcut {
        id: previousPhotoShortcut

        sequence: "Up"
        onActivated: previousPhotoAction.trigger()
    }

    Shortcut {
        id: nextPhotoShortcut

        sequence: "Down"
        onActivated: nextPhotoAction.trigger()
    }

    Action {
        id: nextFailedAction

        text: qsTr("Next failed photo")
        enabled: !root.dialogIsOpen && root.session.failedCount > 0
        onTriggered: root.session.selectNextFailed()
    }

    Action {
        id: zoomInAction

        text: qsTr("Zoom in")
        shortcut: "Ctrl++"
        enabled: !root.dialogIsOpen && root.session.hasImage && photoView.canZoomIn
        onTriggered: photoView.zoomIn()
    }

    // The same key without Shift on keyboards where the plus sign needs it
    Shortcut {
        sequence: "Ctrl+="
        onActivated: zoomInAction.trigger()
    }

    Action {
        id: zoomOutAction

        text: qsTr("Zoom out")
        shortcut: "Ctrl+-"
        enabled: !root.dialogIsOpen && root.session.hasImage && photoView.canZoomOut
        onTriggered: photoView.zoomOut()
    }

    Action {
        id: fitAction

        text: qsTr("Fit")
        shortcut: "Ctrl+0"
        enabled: !root.dialogIsOpen && root.session.hasImage
        onTriggered: photoView.fit()
    }

    Action {
        id: actualSizeAction

        text: qsTr("100%")
        shortcut: "Ctrl+1"
        enabled: !root.dialogIsOpen && root.session.hasImage
        onTriggered: photoView.showActualSize()
    }

    Action {
        id: keepOriginalAction

        // The key is in the text, because it is no shortcut that a menu could show.
        text: qsTr("Show original (hold %1)").arg(app.shortcutText("O"))
        checkable: true
        enabled: !root.dialogIsOpen && (root.session.hasCutout || checked)
    }

    Action {
        id: nextBackgroundAction

        text: qsTr("Next background (%1)").arg(app.shortcutText(backgroundShortcut.sequence))
        enabled: !root.dialogIsOpen
        onTriggered: backgroundModel.next()
    }

    // Not in the action, which would repeat while the key is held and make the photo flash
    Shortcut {
        id: backgroundShortcut

        sequence: "B"
        autoRepeat: false
        onActivated: nextBackgroundAction.trigger()
    }

    FreshDialog {
        id: addPhotosDialog

        sourceComponent: FileDialog {
            title: qsTr("Add photos")
            fileMode: FileDialog.OpenFiles
            nameFilters: [qsTr("Photos (%1)").arg(root.session.filePatterns), qsTr("All files (*)")]
            onAccepted: root.session.open(selectedFiles)
            Component.onCompleted: currentFolder = root.session.photoFolder
        }
    }

    FreshDialog {
        id: addFolderDialog

        sourceComponent: FolderDialog {
            title: qsTr("Add all photos in a folder")
            onAccepted: root.session.open([selectedFolder])
            Component.onCompleted: currentFolder = root.session.photoFolder
        }
    }

    ClearDialog {
        id: clearDialog

        // Not in the dialog, because it has no parent until it opens
        width: Math.min(400, root.width - 32)
        count: root.session.count
        onAccepted: {
            root.session.clear();
            root.releaseOriginal();
        }
    }

    PhotoMenu {
        id: photoMenu

        reveal: revealAction
        copyName: copyNameAction
        clearList: clearAction
        // A native menu gets the release of the key, but the window keeps the focus.
        onAboutToShow: root.holdsOriginal = false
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
        id: keyScope

        anchors.fill: parent
        focus: true
        // Also false while another window is active
        onActiveFocusChanged: {
            if (!activeFocus)
                root.holdsOriginal = false;
        }
        Keys.onPressed: event => {
            event.accepted = event.key === Qt.Key_O && event.modifiers === Qt.NoModifier;
            if (event.accepted && !event.isAutoRepeat)
                root.holdsOriginal = true;
        }
        Keys.onReleased: event => {
            event.accepted = event.key === Qt.Key_O;
            if (event.accepted && !event.isAutoRepeat)
                root.releaseOriginal();
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            SplitView {
                id: splitView

                // So that the controls above the photo fit
                readonly property real photoMinimumWidth: Math.max(300, photoToolBar.minimumWidth)

                Layout.fillWidth: true
                Layout.fillHeight: true
                // The width that the user chose no longer depends on the window.
                onResizingChanged: {
                    if (resizing)
                        photoList.SplitView.preferredWidth = photoList.width;
                }

                PhotoList {
                    id: photoList

                    SplitView.preferredWidth: Math.round(Math.min(380, root.width * 0.33))
                    SplitView.minimumWidth: 150
                    SplitView.maximumWidth: splitView.width - splitView.photoMinimumWidth
                    session: root.session
                    menu: photoMenu
                }

                ColumnLayout {
                    SplitView.fillWidth: true
                    SplitView.minimumWidth: splitView.photoMinimumWidth
                    spacing: 0

                    // In the scope and not the header of the window, so that its controls pass the key O on
                    PhotoToolBar {
                        id: photoToolBar

                        Layout.fillWidth: true
                        appModel: app
                        session: root.session
                        backgrounds: backgroundModel
                        zoomOut: zoomOutAction
                        zoomIn: zoomInAction
                        fit: fitAction
                        actualSize: actualSizeAction
                        backgroundKey: app.shortcutText(backgroundShortcut.sequence)
                        showsOriginal: root.showsOriginal
                        blocked: root.dialogIsOpen
                        keyTarget: keyScope
                        onOriginalHeld: root.holdsOriginal = true
                        onOriginalReleased: root.releaseOriginal()
                    }

                    // Neutral, because a color would change how the edge of a cutout looks. Depends on
                    // the palette, because Qt can report a dark color scheme on Linux and keep light
                    // controls.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        color: root.palette.window.hslLightness < 0.5 ? "#4a4a4a" : "#b4b4b4"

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
                            onModelRequested: modelFlow.offerAction.trigger()
                        }
                    }
                }
            }

            StatusLine {
                Layout.fillWidth: true
                Layout.margins: 8
                // The macOS style adds its own space around the button whose height is always reserved.
                Layout.topMargin: hasMacStyle ? 0 : 8
                Layout.bottomMargin: hasMacStyle ? 0 : 8
                session: root.session
                updates: root.updates
                nextFailed: nextFailedAction
                cancelExport: exportFlow.cancelAction
                showUpdate: updateFlow.showAction
                hasMacStyle: app.controlStyle === "macOS"
                modelProblem: photoMessage.omitsModelProblem ? root.session.modelProblem : ""
            }
        }
    }

    ExportFlow {
        id: exportFlow

        anchors.fill: parent
        exporter: root.session.exporter
        blocked: root.dialogIsOpen
        onClosingConfirmed: root.close()
    }

    ModelFlow {
        id: modelFlow

        anchors.fill: parent
        model: root.session.model
        blocked: root.dialogIsOpen
        needsModel: root.session.needsModelFile
        source: app.modelPage
        markdown: app.modelLicense
    }

    UpdateFlow {
        id: updateFlow

        anchors.fill: parent
        updates: root.updates
        blocked: root.dialogIsOpen
    }

    DropArea {
        id: dropArea

        anchors.fill: parent
        keys: ["text/uri-list"]
        onDropped: drop => {
            // Otherwise the other app shows the drop as refused.
            drop.accept(Qt.CopyAction);
            const idLists = 'application/x-qt-windows-mime;value="Shell IDList Array"';
            root.session.openDrop(drop.urls, drop.getDataAsArrayBuffer(idLists));
        }

        Rectangle {
            anchors.fill: parent
            visible: dropArea.containsDrag
            color: "transparent"
            border.color: root.palette.highlight
            border.width: 3
        }
    }
}
