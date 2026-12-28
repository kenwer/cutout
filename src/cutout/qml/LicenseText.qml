import QtQuick
import QtQuick.Controls

// A long Markdown text, such as a license, to read and scroll with the mouse or the keyboard.
// It is a TextEdit in a frame, because the macOS style does not allow changes to its TextArea.
Rectangle {
    id: root

    required property string markdown
    property string name: qsTr("License of the cutout model")
    // Gets the keys that scroll
    readonly property alias keyTarget: area
    // As in other apps, a click does not show where the focus is.
    readonly property bool showsFocus: area.activeFocus && !area.clicked

    function scrollBy(distance: real): void {
        flickable.contentY = Math.max(0, Math.min(flickable.contentY + distance, flickable.contentHeight - flickable.height));
    }

    function takeFocus(): void {
        area.forceActiveFocus(Qt.TabFocusReason);
    }

    implicitHeight: 280
    color: palette.base
    border.color: showsFocus ? palette.highlight : palette.mid
    border.width: showsFocus ? 2 : 1

    Flickable {
        id: flickable

        anchors.fill: parent
        anchors.margins: 2
        contentHeight: area.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AlwaysOn
        }

        TextEdit {
            id: area

            property bool clicked: false

            width: flickable.width
            padding: 8
            // The scroll bar covers the edge.
            rightPadding: 20
            readOnly: true
            activeFocusOnTab: true
            wrapMode: TextEdit.Wrap
            textFormat: TextEdit.MarkdownText
            text: root.markdown
            color: palette.text
            selectionColor: palette.highlight
            selectedTextColor: palette.highlightedText
            Accessible.role: Accessible.EditableText
            Accessible.readOnly: true
            Accessible.name: root.name
            onActiveFocusChanged: {
                if (!activeFocus)
                    clicked = false;
            }
            onLinkActivated: link => Qt.openUrlExternally(link)
            // The text has no visible cursor that the arrow keys could move.
            Keys.onUpPressed: root.scrollBy(-40)
            Keys.onDownPressed: root.scrollBy(40)
            Keys.onPressed: event => {
                event.accepted = true;
                switch (event.key) {
                case Qt.Key_PageUp:
                    root.scrollBy(-flickable.height * 0.9);
                    break;
                case Qt.Key_PageDown:
                case Qt.Key_Space:
                    root.scrollBy(flickable.height * 0.9);
                    break;
                case Qt.Key_Home:
                    root.scrollBy(-flickable.contentHeight);
                    break;
                case Qt.Key_End:
                    root.scrollBy(flickable.contentHeight);
                    break;
                default:
                    event.accepted = false;
                }
            }

            PointHandler {
                onActiveChanged: {
                    if (active)
                        area.clicked = true;
                }
            }
        }
    }
}
