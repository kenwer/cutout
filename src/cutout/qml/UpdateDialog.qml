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

    // The last one, whichever buttons there are
    function focusMainButton(): void {
        (buttons.itemAt(buttons.count - 1) as DialogButton)?.takeFocus();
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
                    return qsTr("You have version %1. Download the new version from its page and install it in the same way.").arg(installed);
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

    onOpened: focusMainButton()

    footer: DialogButtonBox {
        padding: 16
        topPadding: 0
        // The keys that the buttons do not use scroll the notes, without a click on them first.
        Keys.forwardTo: root.isAvailable ? [notes.keyTarget] : []

        // Buttons that are only invisible would leave gaps.
        Repeater {
            id: buttons

            model: {
                if (root.isAvailable)
                    return ["later", "page"];
                return root.hasFailed ? ["close", "page", "again"] : ["close"];
            }

            DialogButton {
                required property string modelData
                required property int index

                text: {
                    switch (modelData) {
                    case "later":
                        return qsTr("Not now");
                    case "page":
                        return qsTr("Download page");
                    case "again":
                        return qsTr("Try again");
                    default:
                        return qsTr("Close");
                    }
                }
                DialogButtonBox.buttonRole: {
                    if (modelData === "later" || modelData === "close")
                        return DialogButtonBox.RejectRole;
                    // At the place of the main action, but without closing the dialog if the check failed
                    return root.isAvailable ? DialogButtonBox.AcceptRole : DialogButtonBox.ActionRole;
                }
                // The other buttons are new too, after a check that was watched.
                Component.onCompleted: Qt.callLater(root.focusMainButton)
                onClicked: {
                    if (modelData === "page")
                        root.openPage();
                    else if (modelData === "again")
                        root.updates.check();
                }
            }
        }
    }
}
