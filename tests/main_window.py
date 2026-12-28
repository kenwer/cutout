"""Helpers for tests that use the main window."""

from collections.abc import Callable, Iterator
from typing import cast

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from cutout.app import load_window
from cutout.viewmodels import ExportViewModel, ModelViewModel, SessionViewModel


def open_window(session: SessionViewModel) -> tuple[QQuickWindow, Callable[[], None]]:
    """Open the main window, and return it with a function that closes it."""
    engine = load_window(session)
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)

    def close() -> None:
        session.stop()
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


def click_button(window: QQuickWindow, text: str) -> None:
    button = find_button(window, text)
    center = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
    QTest.mouseClick(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center.toPoint()
    )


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
