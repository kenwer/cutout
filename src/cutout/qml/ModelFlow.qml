import QtQuick
import QtQuick.Dialogs
import Cutout

// The dialogs that lead to the cutout model: the offer, the license, and the choice of a file
Item {
    id: root

    required property ModelViewModel model
    required property string source
    required property string markdown
    // An own property, because all values of the model share one signal
    readonly property string problem: model.problem
    // Wrapping text cannot find its height for the width of 0 that comes before the first layout.
    readonly property real dialogWidth: width > 0 ? Math.min(460, width - 32) : 460
    // What follows when the license is accepted
    property bool wantsFile: false

    function offer(): void {
        offerDialog.open();
    }

    function askForLicense(file: bool): void {
        wantsFile = file;
        if (model.licenseAccepted)
            proceed();
        else
            licenseDialog.open();
    }

    function proceed(): void {
        if (wantsFile)
            fileDialog.open();
        else
            model.download();
    }

    onProblemChanged: {
        if (problem)
            offerDialog.open();
    }

    ModelOfferDialog {
        id: offerDialog

        width: root.dialogWidth
        model: root.model
        source: root.source
        onDownloadChosen: root.askForLicense(false)
        onFileChosen: root.askForLicense(true)
    }

    ModelLicenseDialog {
        id: licenseDialog

        width: root.width > 0 ? Math.min(640, root.width - 32) : 640
        maximumHeight: root.height - 32
        markdown: root.markdown
        onAccepted: {
            root.model.acceptLicense();
            root.proceed();
        }
    }

    FileDialog {
        id: fileDialog

        title: qsTr("Choose the file of the cutout model")
        nameFilters: [qsTr("ONNX models (*.onnx)"), qsTr("All files (*)")]
        onAccepted: root.model.copyFile(selectedFile)
    }
}
