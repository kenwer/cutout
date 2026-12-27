pragma ComponentBehavior: Bound

import QtQuick
import Cutout

// Shows a photo or its cutout with the zoom and position of a view, and turns input into changes of the view.
Item {
    id: root

    required property ViewTransformModel view
    // The parts of each image, with their position x and y in photo pixels and their source
    required property list<var> originalTiles
    // Empty without a cutout
    required property list<var> cutoutTiles
    // A BackgroundModel.Choice, only shown behind a cutout
    required property int background
    // Shows the original although there is a cutout
    required property bool showsOriginal
    readonly property bool showsCutout: cutoutTiles.length > 0 && !showsOriginal
    readonly property size imageSize: view.photoSize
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

    Rectangle {
        x: root.view.offsetX
        y: root.view.offsetY
        width: root.imageSize.width * root.view.scale
        height: root.imageSize.height * root.view.scale
        visible: root.showsCutout
        color: root.background === BackgroundModel.Black ? "black" : "white"

        // Moves with the image, but its squares keep their size
        Image {
            anchors.fill: parent
            visible: root.background === BackgroundModel.Checkerboard
            source: "checkerboard.png"
            fillMode: Image.Tile
            horizontalAlignment: Image.AlignLeft
            verticalAlignment: Image.AlignTop
            smooth: false
        }
    }

    // Both images are loaded, so that one replaces the other in the same frame. The graphics card
    // only gets the original when it is shown for the first time.
    TiledPhoto {
        tiles: root.originalTiles
        visible: !root.showsCutout
    }

    TiledPhoto {
        tiles: root.cutoutTiles
        visible: root.showsCutout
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

    component TiledPhoto: Item {
        id: photo

        required property list<var> tiles

        x: root.view.offsetX
        y: root.view.offsetY
        scale: root.view.scale
        transformOrigin: Item.TopLeft

        Repeater {
            model: photo.tiles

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
}
