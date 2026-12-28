import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// One photo of the list, with its name and status
ItemDelegate {
    id: root

    required property string name
    required property int photoState
    readonly property bool failed: photoState === PhotoListModel.Failed
    readonly property string status: {
        switch (photoState) {
        case PhotoListModel.Loading:
            return qsTr("Loading");
        case PhotoListModel.Computing:
            return qsTr("Computing");
        case PhotoListModel.Ready:
            return qsTr("Ready");
        case PhotoListModel.Failed:
            return qsTr("Failed");
        default:
            return qsTr("Waiting");
        }
    }

    // The scroll bar covers the edge.
    rightPadding: 20
    Accessible.name: qsTr("%1, %2").arg(name).arg(status)
    Accessible.selected: highlighted

    background: Rectangle {
        color: root.highlighted ? root.palette.mid : root.hovered ? root.palette.midlight : "transparent"

        Rectangle {
            width: 4
            height: parent.height
            visible: root.highlighted
            color: root.palette.dark
        }

        Rectangle {
            anchors.fill: parent
            visible: root.visualFocus
            color: "transparent"
            border.color: root.palette.highlight
            border.width: 2
        }
    }

    contentItem: RowLayout {
        spacing: 8

        Label {
            Layout.fillWidth: true
            text: root.name
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            Accessible.ignored: true
        }

        Label {
            text: root.failed ? qsTr("! %1").arg(root.status) : root.status
            font.bold: root.failed
            Accessible.ignored: true
        }
    }
}
