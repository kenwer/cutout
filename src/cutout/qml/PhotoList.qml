pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import Cutout

// The names and states of all photos, on the background that the system uses for lists
Rectangle {
    id: root

    required property SessionViewModel session
    required property Menu menu

    color: palette.base

    ListView {
        anchors.fill: parent
        clip: true
        model: root.session.photos
        currentIndex: root.session.currentIndex
        keyNavigationEnabled: false
        highlightMoveDuration: 0
        boundsBehavior: Flickable.StopAtBounds
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Photos")
        ScrollBar.vertical: ScrollBar {}

        delegate: PhotoRow {
            required property int index

            width: ListView.view.width
            highlighted: ListView.isCurrentItem
            onClicked: root.session.select(index)
            ContextMenu.menu: root.menu
            ContextMenu.onRequested: root.session.select(index)
        }
    }
}
