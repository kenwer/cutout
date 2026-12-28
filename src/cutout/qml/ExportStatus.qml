import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The progress of the export in the status line
RowLayout {
    id: root

    required property ExportViewModel exporter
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

    Button {
        text: qsTr("Cancel export")
        enabled: !root.exporter.canceling
        onClicked: root.exporter.cancel()
    }
}
