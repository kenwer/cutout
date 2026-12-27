import QtQuick
import QtQuick.Controls.Basic

// A long Markdown text, such as a license, to read and scroll with the mouse or the keyboard
Flickable {
    id: root

    required property string markdown
    property string name: qsTr("License of the cutout model")

    function scrollBy(distance: real): void {
        contentY = Math.max(0, Math.min(contentY + distance, contentHeight - height));
    }

    function takeFocus(): void {
        area.forceActiveFocus(Qt.TabFocusReason);
    }

    implicitHeight: 280
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {
        policy: ScrollBar.AlwaysOn
    }

    TextArea.flickable: TextArea {
        id: area

        // The scroll bar covers the edge.
        rightPadding: 20
        readOnly: true
        activeFocusOnTab: true
        wrapMode: TextArea.Wrap
        textFormat: TextArea.MarkdownText
        text: root.markdown
        Accessible.name: root.name
        onLinkActivated: link => Qt.openUrlExternally(link)
        // The text has no visible cursor that the arrow keys could move.
        Keys.onUpPressed: root.scrollBy(-40)
        Keys.onDownPressed: root.scrollBy(40)
        Keys.onPressed: event => {
            event.accepted = true;
            switch (event.key) {
            case Qt.Key_PageUp:
                root.scrollBy(-root.height * 0.9);
                break;
            case Qt.Key_PageDown:
            case Qt.Key_Space:
                root.scrollBy(root.height * 0.9);
                break;
            case Qt.Key_Home:
                root.scrollBy(-root.contentHeight);
                break;
            case Qt.Key_End:
                root.scrollBy(root.contentHeight);
                break;
            default:
                event.accepted = false;
            }
        }

        background: Rectangle {
            color: area.palette.base
            border.color: area.activeFocus ? area.palette.highlight : area.palette.mid
            border.width: area.activeFocus ? 2 : 1
        }
    }
}
