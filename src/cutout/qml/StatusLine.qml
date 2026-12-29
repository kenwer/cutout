import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// The name of the current photo, the counts, and the progress, which goes below them in a small window
GridLayout {
    id: root

    required property SessionViewModel session
    required property UpdateViewModel updates
    required property Action nextFailed
    required property Action cancelExport
    required property Action showUpdate
    required property bool hasMacStyle
    // What is wrong with the model, unless it is said elsewhere
    required property string modelProblem

    columns: photoStatus.implicitWidth + columnSpacing + Math.max(exportStatus.implicitWidth, modelStatus.implicitWidth) <= width ? 2 : 1

    RowLayout {
        id: photoStatus

        Layout.fillWidth: true
        Layout.minimumHeight: nextFailedButton.implicitHeight
        spacing: 12

        // Gets the space that the rest does not need. Its width does not depend on the name, so that the
        // photo keeps its place when another one is shown. Cut in the middle, because names often differ
        // only at the end.
        ElidedLabel {
            Layout.fillWidth: true
            Layout.minimumWidth: 200
            Layout.preferredWidth: 200
            elide: Text.ElideMiddle
            text: root.session.count ? root.session.currentName : qsTr("No photos")
        }

        Label {
            visible: root.session.count > 0
            text: qsTr("%1 of %2 ready").arg(root.session.readyCount).arg(root.session.count)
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

        // The layout rounds the width of a text down, which would cut its end, hence Math.ceil.
        ElidedLabel {
            Layout.fillWidth: true
            Layout.preferredWidth: Math.ceil(implicitWidth)
            Layout.maximumWidth: Math.ceil(implicitWidth)
            visible: text !== ""
            text: {
                const parts = [];
                if (root.updates.savingFailed)
                    parts.push(qsTr("! The setting could not be saved and is only valid until you close Cutout"));
                if (root.session.revealProblem)
                    parts.push(qsTr("! %1").arg(root.session.revealProblem));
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

        ElidedLabel {
            Layout.fillWidth: true
            Layout.preferredWidth: Math.ceil(implicitWidth)
            Layout.maximumWidth: Math.ceil(implicitWidth)
            visible: text !== ""
            text: root.modelProblem ? qsTr("! %1").arg(root.modelProblem) : ""
        }

        // Makes room for the progress, because nobody installs an update then.
        Button {
            action: root.showUpdate
            visible: root.updates.newVersion !== "" && !root.session.exporter.active && !root.session.model.active
        }
    }

    ExportStatus {
        id: exportStatus

        exporter: root.session.exporter
        cancelExport: root.cancelExport
        hasMacStyle: root.hasMacStyle
    }

    // Never at the same time as an export, which needs the model
    ModelStatus {
        id: modelStatus

        model: root.session.model
    }
}
