pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// Says if there is a newer version of the app, also while this is still being checked
AppDialog {
    id: root

    required property UpdateViewModel updates
    required property real maximumHeight
    readonly property bool isAvailable: updates.phase === UpdateViewModel.Available
    readonly property bool hasFailed: updates.phase === UpdateViewModel.Failed
    readonly property bool isChecking: updates.phase === UpdateViewModel.Checking

    function openPage(): void {
        Qt.openUrlExternally(updates.page);
        close();
    }

    height: Math.min(implicitHeight, maximumHeight)
    title: {
        if (isAvailable)
            return qsTr("Cutout %1 is available").arg(updates.newVersion);
        if (hasFailed)
            return qsTr("The check for updates failed");
        return isChecking ? qsTr("Checking for updates") : qsTr("Cutout is up to date");
    }

    contentItem: ColumnLayout {
        spacing: 8

        RowLayout {
            visible: root.isChecking
            spacing: 8

            BusyIndicator {
                Layout.preferredWidth: 32
                Layout.preferredHeight: 32
                running: root.isChecking
            }

            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("Looking for a newer version on GitHub")
            }
        }

        Label {
            Layout.fillWidth: true
            visible: !root.isChecking
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            text: {
                const installed = root.updates.installedVersion;
                if (root.isAvailable)
                    return qsTr("You have version %1. Download the new version from its page and install it like the first time.").arg(installed);
                if (root.hasFailed)
                    return qsTr("! %1.").arg(root.updates.problem);
                return qsTr("Version %1 is the latest one for this computer.").arg(installed);
            }
        }

        Label {
            Layout.fillWidth: true
            visible: root.hasFailed
            wrapMode: Text.Wrap
            text: qsTr("You have version %1. The download page shows if there is a newer one.").arg(root.updates.installedVersion)
        }

        LongText {
            id: notes

            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.isAvailable
            name: qsTr("What is new")
            // Made by release_notes.py, which leaves nothing in it that could load something.
            textFormat: TextEdit.RichText
            text: root.updates.notes
        }
    }

    onOpened: {
        for (const buttons of [availableButtons, failedButtons, closeButtons]) {
            if (buttons.visible)
                buttons.mainButton.takeFocus();
        }
    }

    // One row of buttons for each result, because a button that is only invisible leaves a gap
    footer: Item {
        implicitHeight: closeButtons.implicitHeight

        Buttons {
            id: availableButtons

            visible: root.isAvailable
            mainButton: pageButton
            // The keys that the buttons do not use scroll the notes, without a click on them first.
            Keys.forwardTo: notes.keyTarget
            onAccepted: root.openPage()

            DialogButton {
                text: qsTr("Not now")
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }

            DialogButton {
                id: pageButton

                text: qsTr("Download page")
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }

        Buttons {
            id: failedButtons

            visible: root.hasFailed
            mainButton: againButton
            onAccepted: root.updates.check()

            DialogButton {
                text: qsTr("Close")
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }

            DialogButton {
                text: qsTr("Download page")
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: root.openPage()
            }

            DialogButton {
                id: againButton

                text: qsTr("Try again")
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }

        Buttons {
            id: closeButtons

            visible: !root.isAvailable && !root.hasFailed
            mainButton: closeButton

            DialogButton {
                id: closeButton

                text: qsTr("Close")
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    component Buttons: DialogButtonBox {
        required property DialogButton mainButton

        width: parent.width
        padding: 16
        topPadding: 0
        onRejected: root.close()
        // The result of a check can replace the buttons while the user looks at them.
        onVisibleChanged: {
            if (visible)
                mainButton.takeFocus();
        }
    }
}
