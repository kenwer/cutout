import QtQuick
import QtQuick.Controls

// What all dialogs share. The styles leave little space at the edges.
Dialog {
    id: root

    anchors.centerIn: parent
    modal: true
    padding: 16

    header: Label {
        text: root.title
        font.bold: true
        elide: Text.ElideRight
        padding: 16
        bottomPadding: 0
    }
}
