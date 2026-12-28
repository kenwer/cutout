pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import Cutout

// All commands. macOS shows the menus at the top of the screen, other systems in the window.
MenuBar {
    id: root

    required property Action addPhotos
    required property Action addFolder
    required property Action exportAll
    required property Action cancelExport
    required property Action reveal
    required property Action copyName
    required property Action clearList
    required property Action keepOriginal
    required property Action nextBackground
    required property Action zoomIn
    required property Action zoomOut
    required property Action fit
    required property Action actualSize
    required property Action previousPhoto
    required property Action nextPhoto
    required property Action nextFailed
    required property Action getModel
    required property Action cancelModel
    required property Action about
    required property BackgroundModel backgrounds
    // Whether any dialog of the window is open
    required property bool blocked
    readonly property bool isNative: Qt.platform.pluginName === "cocoa"

    signal quitRequested

    // Native menus show their items even if they are not visible, so these are added or removed.
    Component.onCompleted: {
        if (!isNative) {
            editMenu.removeItem(selectAllItem);
            fileMenu.addItem(separator.createObject(fileMenu.contentItem) as MenuSeparator);
            fileMenu.addAction(quitAction);
        }
    }

    // macOS has its own in the app menu.
    Action {
        id: quitAction

        text: qsTr("Quit")
        shortcut: root.isNative ? "" : StandardKey.Quit
        onTriggered: root.quitRequested()
    }

    Component {
        id: separator

        MenuSeparator {}
    }

    WideMenu {
        id: fileMenu

        title: qsTr("&File")

        MenuItem {
            action: root.addPhotos
        }

        MenuItem {
            action: root.addFolder
        }

        MenuSeparator {}

        MenuItem {
            action: root.exportAll
        }

        MenuItem {
            action: root.cancelExport
        }
    }

    WideMenu {
        id: editMenu

        title: qsTr("&Edit")

        MenuItem {
            action: root.reveal
        }

        MenuItem {
            action: root.copyName
        }

        MenuSeparator {}

        MenuItem {
            action: root.clearList
        }

        // The file dialogs of macOS need it for Cmd+A. Qt connects it to the command of macOS by its
        // text, but not if it is added later.
        MenuItem {
            id: selectAllItem

            action: Action {
                text: qsTr("Select All")
                shortcut: root.isNative ? StandardKey.SelectAll : ""
            }
        }
    }

    WideMenu {
        title: qsTr("&View")

        MenuItem {
            action: root.keepOriginal
        }

        WideMenu {
            title: qsTr("Background")

            BackgroundAction {
                text: qsTr("Checkered")
                choice: BackgroundModel.Checkerboard
            }

            BackgroundAction {
                text: qsTr("White")
                choice: BackgroundModel.White
            }

            BackgroundAction {
                text: qsTr("Black")
                choice: BackgroundModel.Black
            }

            MenuSeparator {}

            MenuItem {
                action: root.nextBackground
            }
        }

        MenuSeparator {}

        MenuItem {
            action: root.zoomIn
        }

        MenuItem {
            action: root.zoomOut
        }

        MenuItem {
            action: root.fit
        }

        MenuItem {
            action: root.actualSize
        }

        MenuSeparator {}

        MenuItem {
            action: root.previousPhoto
        }

        MenuItem {
            action: root.nextPhoto
        }

        MenuItem {
            action: root.nextFailed
        }
    }

    WideMenu {
        title: qsTr("&Help")

        MenuItem {
            action: root.getModel
        }

        MenuItem {
            action: root.cancelModel
        }

        // Qt moves it to the app menu of macOS, because its text starts with "About".
        MenuItem {
            action: root.about
        }
    }

    ActionGroup {
        id: backgroundGroup
    }

    component WideMenu: Menu {
        // Otherwise FluentWinUI3 cuts texts that need more than 200 pixels.
        width: {
            let widest = implicitWidth;
            for (let index = 0; index < count; ++index)
                widest = Math.max(widest, itemAt(index).implicitWidth + leftPadding + rightPadding);
            return Math.ceil(widest);
        }
    }

    component BackgroundAction: Action {
        // A BackgroundModel.Choice
        required property int choice

        enabled: !root.blocked
        checkable: true
        checked: root.backgrounds.current === choice
        ActionGroup.group: backgroundGroup
        onTriggered: root.backgrounds.current = choice
    }
}
