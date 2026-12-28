import QtQuick
import QtQuick.Controls
import Cutout

// The action that starts an export, and the dialogs that follow
Item {
    id: root

    required property ExportViewModel exporter
    // Whether any dialog of the window is open
    required property bool blocked
    readonly property alias action: exportAction
    readonly property alias cancelAction: cancelExportAction
    readonly property bool dialogIsOpen: optionsDialog.visible || existingDialog.visible || summaryDialog.visible || closeDialog.visible
    // Own properties, because all values of the exporter share one signal
    readonly property bool asking: exporter.asking
    readonly property string problem: exporter.problem
    readonly property bool hasSummary: exporter.hasSummary
    readonly property bool interruptedByClosing: exporter.interruptedByClosing
    // Wrapping text cannot find its height for the width of 0 that comes before the first layout.
    readonly property real dialogWidth: width > 0 ? Math.min(440, width - 32) : 440
    property bool closingIsConfirmed: false

    signal closingConfirmed

    // Return whether the window may close now. If not, closingConfirmed follows if the user agrees.
    function confirmClosing(): bool {
        if (closingIsConfirmed || !interruptedByClosing)
            return true;
        closeDialog.open();
        return false;
    }

    onAskingChanged: {
        if (asking)
            existingDialog.open();
        else
            existingDialog.close();
    }
    onProblemChanged: {
        if (problem)
            optionsDialog.open();
    }
    onHasSummaryChanged: {
        if (hasSummary)
            summaryDialog.open();
    }
    // The question is pointless when the export has ended or needs another answer first.
    onInterruptedByClosingChanged: {
        if (!interruptedByClosing)
            closeDialog.close();
    }

    Action {
        id: exportAction

        text: qsTr("Export...")
        shortcut: "Ctrl+E"
        enabled: !root.blocked && root.exporter.available
        onTriggered: optionsDialog.open()
    }

    Action {
        id: cancelExportAction

        text: qsTr("Cancel export")
        enabled: !root.blocked && root.exporter.active && !root.exporter.canceling
        onTriggered: root.exporter.cancel()
    }

    ExportOptionsDialog {
        id: optionsDialog

        width: root.dialogWidth
        exporter: root.exporter
    }

    ExistingFilesDialog {
        id: existingDialog

        width: root.dialogWidth
        exporter: root.exporter
    }

    ExportSummaryDialog {
        id: summaryDialog

        width: root.dialogWidth
        maximumHeight: root.height - 32
        exporter: root.exporter
    }

    CloseDialog {
        id: closeDialog

        width: root.dialogWidth
        onAccepted: {
            root.closingIsConfirmed = true;
            root.closingConfirmed();
        }
    }
}
