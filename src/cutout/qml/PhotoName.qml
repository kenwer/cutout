import QtQuick
import QtQuick.Controls

// The full name of a photo. A long one goes on in the next line, because names often differ only at
// the end. An extremely long one is cut in the middle, so that the photo keeps its
// space.
Label {
    id: root

    required property string name
    // One line is always there.
    required property real maximumHeight
    readonly property int maximumLines: Math.max(1, Math.min(3, Math.floor((maximumHeight - topPadding - bottomPadding) / fontMetrics.height)))
    readonly property bool shortened: metrics.elidedText !== name

    padding: 8
    text: metrics.elidedText
    textFormat: Text.PlainText
    wrapMode: Text.WrapAnywhere
    font.weight: Font.DemiBold
    Accessible.name: name

    TextMetrics {
        id: metrics

        font: root.font
        text: root.name
        elide: Qt.ElideMiddle
        // Less than the space, because a line ends before the first letter that does not fit
        elideWidth: root.maximumLines * (root.width - root.leftPadding - root.rightPadding - 2 * fontMetrics.averageCharacterWidth)
    }

    FontMetrics {
        id: fontMetrics

        font: root.font
    }

    HoverHandler {
        id: hover
    }

    // Not the attached one, which would be wider than the window
    ToolTip {
        visible: root.shortened && hover.hovered
        delay: Application.styleHints.mousePressAndHoldInterval
        text: root.name
        width: Math.min(implicitWidth, root.width)
    }
}
