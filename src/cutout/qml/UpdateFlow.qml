import QtQuick
import QtQuick.Controls
import Cutout

// The commands and the dialog that tell the user about a newer version of the app
Item {
    id: root

    required property UpdateViewModel updates
    // Whether any dialog of the window is open
    required property bool blocked
    readonly property alias checkAction: checkAction
    readonly property alias checkAtStartAction: checkAtStartAction
    readonly property alias showAction: showAction
    readonly property bool dialogIsOpen: dialog.visible

    Action {
        id: checkAction

        text: qsTr("Check for updates...")
        enabled: !root.blocked
        onTriggered: {
            root.updates.check();
            dialog.open();
        }
    }

    Action {
        id: checkAtStartAction

        text: qsTr("Check for updates at start")
        checkable: true
        checked: root.updates.checksAtStart
        enabled: !root.blocked
        onTriggered: root.updates.checksAtStart = checked
    }

    // For the version that is already known, without asking the server again
    Action {
        id: showAction

        text: qsTr("Version %1 is available").arg(root.updates.newVersion)
        enabled: !root.blocked && root.updates.newVersion !== ""
        onTriggered: {
            root.updates.forgetProblem();
            dialog.open();
        }
    }

    UpdateDialog {
        id: dialog

        width: root.width > 0 ? Math.min(520, root.width - 32) : 520
        maximumHeight: root.height - 32
        updates: root.updates
    }
}
