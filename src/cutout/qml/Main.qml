import QtQuick
import QtQuick.Controls.Basic
import Cutout

ApplicationWindow {
    id: root

    width: 960
    height: 640
    visible: true
    title: viewModel.title

    AppViewModel {
        id: viewModel
    }

    Label {
        anchors.centerIn: parent
        text: viewModel.title
    }
}
