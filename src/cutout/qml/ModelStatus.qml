import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Cutout

// The progress of getting the cutout model in the status line
RowLayout {
    id: root

    required property ModelViewModel model
    readonly property string text: {
        if (model.canceling)
            return qsTr("Canceling");
        const text = model.copying ? qsTr("Copying the model: %1 of %2 MB") : qsTr("Downloading the model: %1 of %2 MB");
        return text.arg(Math.floor(model.done / 1e6)).arg(Math.ceil(model.size / 1e6));
    }

    visible: model.active
    spacing: 8

    Label {
        text: root.text
    }

    ProgressBar {
        Layout.fillWidth: true
        Layout.minimumWidth: 40
        Layout.preferredWidth: 100
        Layout.maximumWidth: 100
        to: root.model.size
        value: root.model.done
        Accessible.name: root.text
    }

    Button {
        text: root.model.copying ? qsTr("Cancel copying") : qsTr("Cancel download")
        enabled: !root.model.canceling
        onClicked: root.model.cancel()
    }
}
