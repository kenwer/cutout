"""Helpers for tests that use the main window."""

from collections.abc import Callable, Iterator
from typing import cast

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt
from PySide6.QtQml import QQmlProperty, qmlContext
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from releases import no_updates

from cutout.app import load_window
from cutout.viewmodels import (
    ExportViewModel,
    ModelViewModel,
    SessionViewModel,
    UpdateViewModel,
)


def open_window(
    session: SessionViewModel, updates: UpdateViewModel | None = None
) -> tuple[QQuickWindow, Callable[[], None]]:
    """Open the main window, and return it with a function that closes it."""
    updates = updates or no_updates()
    engine = load_window(session, updates)
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)

    def close() -> None:
        session.stop()
        updates.stop()
        window.close()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    return window, close


def visible_items(window: QQuickWindow) -> Iterator[QQuickItem]:
    """Yield all items, also the rows of a list, which are not children in the sense of Qt."""
    items = [window.contentItem()]
    while items:
        item = items.pop()
        if item.isVisible():
            yield item
            items += item.childItems()


def visible_texts(window: QQuickWindow) -> list[str]:
    return [item.property("text") for item in visible_items(window) if item.property("text")]


def find_button(window: QQuickWindow, text: str) -> QQuickItem:
    (button,) = (
        item
        for item in visible_items(window)
        if item.inherits("QQuickAbstractButton") and item.property("text") == text
    )
    return button


def click(window: QQuickWindow, item: QQuickItem) -> None:
    center = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    button, key = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseClick(window, button, key, center)


def click_button(window: QQuickWindow, text: str) -> None:
    click(window, find_button(window, text))


def background_box(window: QQuickWindow) -> QQuickItem:
    (box,) = (item for item in visible_items(window) if item.inherits("QQuickComboBox"))
    return box


def open_backgrounds(qtbot: QtBot, window: QQuickWindow) -> dict[str, QQuickItem]:
    """Open the list of backgrounds with a click and return its items by their text."""
    box = background_box(window)
    context = qmlContext(window)
    assert context
    # Without a display, a popup in its own window closes at once. The macOS style uses one.
    assert QQmlProperty(box, "popup.popupType", context).write(0)
    click(window, box)
    qtbot.waitUntil(lambda: QQmlProperty(box, "popup.opened", context).read())
    # The items only get their positions with the next frame.
    window.grabWindow()
    return {
        item.property("text"): item
        for item in visible_items(window)
        if item.inherits("QQuickItemDelegate") or item.inherits("QQuickMenuItem")
        if item.property("photoState") is None
    }


def choose_background(qtbot: QtBot, window: QQuickWindow, name: str) -> None:
    click(window, open_backgrounds(qtbot, window)[name])
    context = qmlContext(window)
    assert context
    popup = QQmlProperty(background_box(window), "popup.visible", context)
    qtbot.waitUntil(lambda: not popup.read())


def available_actions(window: QQuickWindow) -> set[str]:
    """Return the enabled actions. macOS can choose them although a dialog is open."""
    return {
        action.property("text")
        for action in window.findChildren(QObject)
        if action.inherits("QQuickAction") and action.property("enabled")
    }


class MenuBar:
    """The menus in the window, used with the mouse."""

    def __init__(self, qtbot: QtBot, window: QQuickWindow) -> None:
        self.qtbot = qtbot
        self.window = window

    def find(self, kind: str) -> dict[str, QQuickItem]:
        """Return the visible items of a type by their text."""
        found = (item for item in visible_items(self.window) if item.inherits(kind))
        return {item.property("text"): item for item in found if item.property("text")}

    def open(self, *path: str) -> dict[str, QQuickItem]:
        """Open a menu, or a menu in a menu, and return the items of all open menus."""
        for title in path:
            before = self.find("QQuickMenuItem")
            menus = self.find("QQuickMenuBarItem") | before
            click(self.window, menus[title])
            self.qtbot.waitUntil(lambda before=before: len(self.items()) > len(before))
            # The items only get their positions with the next frame.
            self.window.grabWindow()
        return self.items()

    def items(self) -> dict[str, QQuickItem]:
        return self.find("QQuickMenuItem")

    def close_menus(self) -> None:
        while self.items():
            QTest.keyClick(self.window, Qt.Key.Key_Escape)
            self.qtbot.wait(20)

    def choose(self, *path: str) -> None:
        """Choose a command in the menus, and wait until they are closed."""
        item = self.open(*path[:-1])[path[-1]]
        assert item.isEnabled()
        click(self.window, item)
        self.qtbot.waitUntil(lambda: not self.items())


def open_dialogs(window: QQuickWindow, kind: str) -> list[QObject]:
    """Return the file or folder dialogs that are open."""
    return [
        item
        for item in window.findChildren(QObject)
        if item.inherits(kind) and item.property("visible")
    ]


def exporter_of(session: SessionViewModel) -> ExportViewModel:
    # QObject.property only knows the types of Qt itself.
    return cast(ExportViewModel, session.exporter)


def model_of(session: SessionViewModel) -> ModelViewModel:
    return cast(ModelViewModel, session.model)
