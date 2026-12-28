import QtQuick
import QtQuick.Controls

// A text in one line. If it does not fit, a tooltip shows all of it.
Label {
    id: root

    readonly property real windowWidth: Window.width

    textFormat: Text.PlainText
    elide: Text.ElideRight

    HoverHandler {
        id: hover
    }

    // Not the attached one, which could be wider than the window
    ToolTip {
        visible: root.truncated && hover.hovered
        delay: Application.styleHints.mousePressAndHoldInterval
        text: root.text
        margins: 8
        width: Math.min(implicitWidth, root.windowWidth - 2 * margins)
    }
}
