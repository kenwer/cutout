import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The controls for looking at the photo, below it. All other commands are only in the menu bar.
ToolBar {
    id: root

    required property AppViewModel appModel
    required property SessionViewModel session
    required property BackgroundModel backgrounds
    required property Action fit
    required property Action actualSize
    // The key for the next background
    required property string backgroundKey
    required property bool showsOriginal
    // Whether any dialog of the window is open
    required property bool blocked
    // Gets the keys before the choice of the background does, which would search its texts for a letter
    required property Item keyTarget

    // The width at which every control has the size that its style wants
    readonly property real fullWidth: controls.implicitWidth + 16

    signal originalHeld
    signal originalReleased

    position: ToolBar.Footer

    RowLayout {
        id: controls

        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        // The buttons of the macOS style have space around them.
        spacing: root.appModel.controlStyle === "macOS" ? 0 : 8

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
    }
}
