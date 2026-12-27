pragma ComponentBehavior: Bound

import QtQuick
import Cutout

// Shows an image with the zoom and position of a view, and turns input into changes of the view.
Item {
    id: root

    required property ViewTransformModel view
    // The parts of the image, each with its position x and y in photo pixels and its source
    required property list<var> tiles
    // Read through all parents, so that the binding follows a move of any of them
    readonly property point windowPosition: {
        let position = Qt.point(0, 0);
        for (let item = root as Item; item; item = item.parent) {
            position.x += item.x;
            position.y += item.y;
        }
        return position;
    }

    clip: true

    Binding {
        root.view.viewport: Qt.rect(root.windowPosition.x, root.windowPosition.y, root.width, root.height)
        root.view.devicePixelRatio: Screen.devicePixelRatio
    }

    Item {
        x: root.view.offsetX
        y: root.view.offsetY
        scale: root.view.scale
        transformOrigin: Item.TopLeft

        Repeater {
            model: root.tiles

            Image {
                required property var modelData

                x: modelData.x
                y: modelData.y
                source: modelData.source
                cache: false
                mipmap: true
                smooth: !root.view.showsPixels
            }
        }
    }

    DragHandler {
        target: null
        cursorShape: Qt.ClosedHandCursor
        onTranslationChanged: delta => root.view.panBy(Qt.point(delta.x, delta.y))
    }

    PinchHandler {
        target: null
        onScaleChanged: delta => root.view.zoomBy(delta, centroid.position)
    }

    // Not a WheelHandler, which only reports one direction
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        onWheel: wheel => root.view.scroll(wheel.pixelDelta, wheel.angleDelta, wheel.modifiers & Qt.ControlModifier, Qt.point(wheel.x, wheel.y))
    }
}
