pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The controls for looking at the photo, above it. All other commands are only in the menu bar.
ToolBar {
    id: root

    required property AppViewModel appModel
    required property SessionViewModel session
    required property BackgroundModel backgrounds
    required property Action zoomOut
    required property Action zoomIn
    required property Action fit
    required property Action actualSize
    // The key for the next background
    required property string backgroundKey
    required property bool showsOriginal
    // Whether any dialog of the window is open
    required property bool blocked
    // Gets the keys before the choice of the background does, which would search its texts for a letter
    required property Item keyTarget

    readonly property bool hasMacStyle: appModel.controlStyle === "macOS"
    // The width that all controls need
    readonly property real minimumWidth: {
        const buttons = [originalButton, zoomOutButton, zoomInButton, fitButton, actualSizeButton];
        const widths = buttons.reduce((sum, button) => sum + button.Layout.minimumWidth, backgroundBox.implicitWidth);
        return Math.ceil(widths + controls.spacing * (buttons.length + 1) + 16 + leftPadding + rightPadding);
    }

    signal originalHeld
    signal originalReleased

    RowLayout {
        id: controls

        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        // The buttons of the macOS style have space around them.
        spacing: root.hasMacStyle ? 0 : 8

        ComboBox {
            id: backgroundBox

            // In the order of BackgroundModel.Choice
            model: [qsTr("Checkered"), qsTr("White"), qsTr("Black")]
            currentIndex: root.backgrounds.current
            implicitContentWidthPolicy: ComboBox.WidestText
            enabled: !root.blocked && root.session.count > 0
            onActivated: index => root.backgrounds.current = index
            Keys.forwardTo: root.keyTarget
            // While its list is open, the keys do not reach the shortcuts and the menu bar of macOS.
            Keys.onShortcutOverride: event => event.accepted = popup.visible
            Accessible.name: qsTr("Background")
            Accessible.description: ToolTip.text
            ToolTip.visible: (hovered || visualFocus) && !popup.visible
            ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
            ToolTip.text: qsTr("Next background (%1)").arg(root.backgroundKey)
        }

        ActionButton {
            id: originalButton

            hasSpaceAround: root.hasMacStyle
            text: qsTr("Show original")
            shortcutText: qsTr("hold %1").arg(root.appModel.shortcutText("O"))
            // It stays enabled while it is held, also if the next photo has no cutout.
            enabled: !root.blocked && (root.session.hasCutout || root.showsOriginal)
            down: root.showsOriginal
            onPressedChanged: {
                if (pressed)
                    root.originalHeld();
                else
                    root.originalReleased();
            }
        }

        SignButton {
            id: zoomOutButton

            action: root.zoomOut
            text: "\u2212"
        }

        SignButton {
            id: zoomInButton

            action: root.zoomIn
            text: "+"
        }

        ActionButton {
            id: fitButton

            hasSpaceAround: root.hasMacStyle
            action: root.fit
            shortcutText: root.appModel.shortcutText(root.fit.shortcut)
        }

        ActionButton {
            id: actualSizeButton

            hasSpaceAround: root.hasMacStyle
            action: root.actualSize
            shortcutText: root.appModel.shortcutText(root.actualSize.shortcut)
        }

        Item {
            Layout.fillWidth: true
        }
    }

    // Some styles make every button wide enough for a word, which a sign does not need.
    component SignButton: ActionButton {
        Layout.maximumWidth: hasSpaceAround ? implicitWidth : Math.max(implicitHeight, Layout.minimumWidth)
        hasSpaceAround: root.hasMacStyle
        name: action.text
        shortcutText: root.appModel.shortcutText(action.shortcut)
    }
}
