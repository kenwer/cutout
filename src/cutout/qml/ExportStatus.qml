import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The progress of the export in the status line, and the button that cancels it
RowLayout {
    id: root

    required property ExportViewModel exporter
    required property Action cancelExport
    required property bool hasMacStyle
    readonly property string text: {
        if (exporter.canceling)
            return qsTr("Canceling the export");
        if (exporter.totalCount === 0)
            return "";
        if (exporter.preparing)
            return qsTr("Preparing the export");
        return qsTr("Exporting: %1 of %2 done").arg(exporter.doneCount).arg(exporter.totalCount);
    }

    visible: exporter.active
    spacing: 8

    Label {
        text: root.text
    }

    ProgressBar {
        Layout.fillWidth: true
        Layout.minimumWidth: 40
        Layout.preferredWidth: 100
        Layout.maximumWidth: 100
        value: root.exporter.doneCount / Math.max(1, root.exporter.totalCount)
        Accessible.name: root.text
    }

    ActionButton {
        action: root.cancelExport
        text: root.exporter.canceling ? qsTr("Canceling") : action.text
        stops: true
        hasSpaceAround: root.hasMacStyle
        shortcutText: ""
    }
}
