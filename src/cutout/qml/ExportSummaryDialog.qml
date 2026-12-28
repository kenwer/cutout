pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// Says what was exported, and why some photos were not
AppDialog {
    id: root

    required property ExportViewModel exporter
    required property real maximumHeight
    readonly property var failures: exporter.summaryFailures
    property bool folderProblem: false

    height: Math.min(implicitHeight, maximumHeight)
    title: exporter.summaryCanceled ? qsTr("Export canceled") : qsTr("Export finished")
    onOpened: {
        folderProblem = false;
        closeButton.takeFocus();
    }

    contentItem: ColumnLayout {
        spacing: 8

        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("%1 of %2 cutouts were exported.").arg(root.exporter.summaryExported).arg(root.exporter.summaryTotal)
        }

        Label {
            Layout.fillWidth: true
            visible: root.exporter.summarySkipped > 0
            wrapMode: Text.Wrap
            text: qsTr("Not exported, because you canceled: %1").arg(root.exporter.summarySkipped)
        }

        Label {
            Layout.fillWidth: true
            visible: root.exporter.summaryAdded > 0
            wrapMode: Text.Wrap
            text: qsTr("Not included, because they were opened during the export: %1").arg(root.exporter.summaryAdded)
        }

        Label {
            Layout.fillWidth: true
            visible: root.failures.length > 0
            font.bold: true
            text: qsTr("! %1 failed").arg(root.failures.length)
        }

        ListView {
            id: list

            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: Math.min(contentHeight, 260)
            visible: root.failures.length > 0
            clip: true
            activeFocusOnTab: true
            keyNavigationEnabled: true
            boundsBehavior: Flickable.StopAtBounds
            model: root.failures
            highlightMoveDuration: 0
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Failed photos")
            ScrollBar.vertical: ScrollBar {
                policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            }

            delegate: Column {
                id: row

                required property var modelData
                required property int index
                // Failures with the same reason follow each other, so it is shown once for all.
                readonly property bool isFirst: index === 0 || root.failures[index - 1].reason !== modelData.reason

                width: ListView.view.width - 16
                topPadding: isFirst && index > 0 ? 8 : 0
                Accessible.role: Accessible.ListItem
                Accessible.name: qsTr("%1: %2").arg(modelData.name).arg(modelData.reason)

                Label {
                    width: parent.width
                    visible: row.isFirst
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    text: qsTr("%1:").arg(row.modelData.reason)
                    Accessible.ignored: true
                }

                Rectangle {
                    width: parent.width
                    height: name.height + 4
                    color: "transparent"
                    border.color: root.palette.highlight
                    border.width: list.activeFocus && row.ListView.isCurrentItem ? 2 : 0

                    Label {
                        id: name

                        x: 12
                        y: 2
                        width: parent.width - x
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        text: row.modelData.name
                        Accessible.ignored: true
                    }
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: root.folderProblem
            wrapMode: Text.Wrap
            text: qsTr("! The folder cannot be opened.")
        }
    }

    footer: DialogButtonBox {
        padding: 16
        topPadding: 0

        DialogButton {
            text: qsTr("Open folder")
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: root.folderProblem = !root.exporter.openFolder()
        }

        DialogButton {
            id: closeButton

            text: qsTr("Close")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
