import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The counts of the photos, and the progress, which goes below them in a small window
GridLayout {
    id: root

    required property SessionViewModel session
    required property Action nextFailed
    // What is wrong with the model, unless it is said elsewhere
    required property string modelProblem

    columns: photoStatus.implicitWidth + columnSpacing + Math.max(exportStatus.implicitWidth, modelStatus.implicitWidth) <= width ? 2 : 1

    RowLayout {
        id: photoStatus

        Layout.fillWidth: true
        Layout.minimumHeight: nextFailedButton.implicitHeight

        Label {
            text: root.session.count ? qsTr("%1 of %2 ready").arg(root.session.readyCount).arg(root.session.count) : qsTr("No photos")
        }

        Button {
            id: nextFailedButton

            action: root.nextFailed
            text: qsTr("%1 failed").arg(root.session.failedCount)
            visible: root.session.failedCount > 0
            Accessible.description: qsTr("Go to the next failed photo")
            ToolTip.visible: hovered || visualFocus
            ToolTip.delay: Application.styleHints.mousePressAndHoldInterval
            ToolTip.text: qsTr("Go to the next failed photo")
        }

        Label {
            Layout.fillWidth: true
            elide: Text.ElideRight
            visible: text !== ""
            text: {
                const parts = [];
                if (root.session.addedCount > 0)
                    parts.push(qsTr("Added: %1").arg(root.session.addedCount));
                if (root.session.knownCount > 0)
                    parts.push(qsTr("Already in the list: %1").arg(root.session.knownCount));
                if (root.session.emptyFolderCount > 0)
                    parts.push(qsTr("Folders without readable photos: %1").arg(root.session.emptyFolderCount));
                if (root.session.refusedCount > 0)
                    parts.push(qsTr("Not opened, because they are not files on this computer: %1").arg(root.session.refusedCount));
                return parts.join(". ");
            }
        }

        Label {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            elide: Text.ElideRight
            textFormat: Text.PlainText
            // Stays visible when it is empty, because it fills the line
            text: root.modelProblem ? qsTr("! %1").arg(root.modelProblem) : ""
        }
    }

    ExportStatus {
        id: exportStatus

        exporter: root.session.exporter
    }

    // Never at the same time as an export, which needs the model
    ModelStatus {
        id: modelStatus

        model: root.session.model
    }
}
