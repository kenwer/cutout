import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Cutout

// Says why the current photo has no cutout, or what is being done
Pane {
    id: root

    required property SessionViewModel session
    readonly property bool busy: {
        switch (session.message) {
        case SessionViewModel.Loading:
        case SessionViewModel.Waiting:
        case SessionViewModel.Computing:
        case SessionViewModel.LoadingModel:
            return true;
        default:
            return false;
        }
    }
    readonly property string text: {
        switch (session.message) {
        case SessionViewModel.NoPhotos:
            return qsTr("Drop photos here, or open them.");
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

        Label {
            Layout.fillWidth: true
            horizontalAlignment: root.busy ? Text.AlignLeft : Text.AlignHCenter
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            text: root.text
        }
    }
}
