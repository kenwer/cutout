import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The commands that are used all the time. All others are only in the menu bar.
ToolBar {
    id: root

    required property AppViewModel appModel
    required property SessionViewModel session
    required property BackgroundModel backgrounds
    required property Action openFolder
    required property Action fit
    required property Action actualSize
    required property Action exportAll
    required property Action cancelExport
    // The key for the next background
    required property string backgroundKey
    required property bool showsOriginal
    // Whether any dialog of the window is open
    required property bool blocked
    // Gets the keys before the choice of the background does, which would search its texts for a letter
    required property Item keyTarget

    readonly property bool hasMacStyle: appModel.controlStyle === "macOS"

    signal originalHeld
    signal originalReleased

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        // The buttons of the macOS style have space around them.
        spacing: root.hasMacStyle ? 0 : 8

        ActionButton {
            action: root.openFolder
            shortcutText: root.appModel.shortcutText(root.openFolder.shortcut)
        }

        ToolSeparator {}

        ComboBox {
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

        ActionButton {
            action: root.fit
            shortcutText: root.appModel.shortcutText(root.fit.shortcut)
        }

        ActionButton {
            action: root.actualSize
            shortcutText: root.appModel.shortcutText(root.actualSize.shortcut)
        }

        Item {
            Layout.fillWidth: true
        }

        // One button for both, so that it keeps the focus of the keyboard
        ActionButton {
            readonly property ExportViewModel exporter: root.session.exporter

            action: exporter.active ? root.cancelExport : root.exportAll
            text: exporter.canceling ? qsTr("Canceling") : action.text
            // On macOS, a blue button is the one that the return key presses.
            highlighted: !root.hasMacStyle && enabled && !exporter.active
            stops: exporter.active
            hasSpaceAround: root.hasMacStyle
            shortcutText: exporter.active ? "" : root.appModel.shortcutText(root.exportAll.shortcut)
        }
    }
}
