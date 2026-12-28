import QtQuick
import QtQuick.Controls

// The commands for the current photo and the list, opened with a right click on a photo
WideMenu {
    id: root

    required property Action reveal
    required property Action copyName
    required property Action clearList

    // Only macOS has native menus without the widgets of Qt.
    popupType: Qt.platform.pluginName === "cocoa" ? Popup.Native : Popup.Item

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
}
