import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Cutout

// Says why the current photo has no cutout, or what is being done
Pane {
    id: root

    required property SessionViewModel session
    required property Action addFolder
    readonly property ModelViewModel model: session.model
    readonly property bool isAboutModel: [SessionViewModel.NoPhotos, SessionViewModel.ModelMissing, SessionViewModel.ModelFailed].includes(session.message)
    // Whether the status line has to say what is wrong with the model. Not while a photo is loading,
    // because it would flash at every step through the photos.
    readonly property bool omitsModelProblem: session.modelProblem !== "" && !model.active && !isAboutModel && session.message !== SessionViewModel.Loading
    // Whether the message can offer to get the model, or say how far that is
    readonly property bool needsModel: session.needsModelFile && isAboutModel
    readonly property bool offersModel: needsModel && !model.active
    readonly property bool offersFolder: session.message === SessionViewModel.NoPhotos
    readonly property bool busy: {
        switch (session.message) {
        case SessionViewModel.Loading:
        case SessionViewModel.Waiting:
        case SessionViewModel.Computing:
        case SessionViewModel.LoadingModel:
            return true;
        case SessionViewModel.ModelMissing:
        case SessionViewModel.ModelFailed:
            return model.active;
        default:
            return false;
        }
    }
    readonly property string text: {
        if (needsModel && model.active && session.message !== SessionViewModel.NoPhotos)
            return qsTr("The cutout starts when the model is ready (%1%).").arg(Math.floor(100 * model.done / model.size));
        switch (session.message) {
        case SessionViewModel.NoPhotos:
            return qsTr("Drop photos or a folder here, or add them in the File menu.");
        case SessionViewModel.Loading:
            return qsTr("Loading %1").arg(session.currentName);
        case SessionViewModel.Waiting:
            return qsTr("Waiting for the cutout");
        case SessionViewModel.Computing:
            return qsTr("Computing the cutout");
        case SessionViewModel.LoadingModel:
            return qsTr("Loading the cutout model");
        case SessionViewModel.ModelMissing:
            return qsTr("%1.\nPhotos can be viewed, but not cut out.").arg(session.modelProblem);
        case SessionViewModel.ModelFailed:
            return qsTr("No cutout can be made.\n%1.").arg(session.modelProblem);
        case SessionViewModel.Unreadable:
            return qsTr("%1 cannot be opened.\n%2.").arg(session.currentName).arg(session.currentError);
        case SessionViewModel.NoCutout:
            return qsTr("%1 has no cutout.\n%2.").arg(session.currentName).arg(session.currentError);
        case SessionViewModel.CannotShow:
            return qsTr("%1 cannot be shown because of an unexpected error.").arg(session.currentName);
        default:
            return "";
        }
    }

    signal modelRequested

    visible: session.message !== SessionViewModel.Nothing
    padding: 12

    background: Rectangle {
        color: root.palette.window
        border.color: root.palette.mid
        radius: 6
    }

    contentItem: RowLayout {
        spacing: 12

        BusyIndicator {
            Layout.preferredWidth: 28
            Layout.preferredHeight: 28
            visible: root.busy
            running: root.visible && root.busy
            Accessible.ignored: true
        }

        ColumnLayout {
            spacing: 8

            Label {
                Layout.fillWidth: true
                horizontalAlignment: root.busy ? Text.AlignLeft : Text.AlignHCenter
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                text: root.text
            }

            Label {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                visible: text !== ""
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                text: {
                    const parts = [];
                    if (root.session.message === SessionViewModel.NoPhotos && root.session.modelProblem && !root.model.active)
                        parts.push(qsTr("%1.").arg(root.session.modelProblem));
                    if (root.offersModel && root.model.canceled)
                        parts.push(qsTr("You canceled it."));
                    return parts.join("\n");
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                // Not from the buttons, which count as hidden while the row is
                visible: root.offersFolder || root.offersModel
                spacing: 8

                Button {
                    visible: root.offersFolder
                    action: root.addFolder
                }

                Button {
                    visible: root.offersModel
                    text: qsTr("Get the model...")
                    onClicked: root.modelRequested()
                }
            }
        }
    }
}
