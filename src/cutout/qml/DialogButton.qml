import QtQuick
import QtQuick.Controls.Basic

// A button that also reacts to the return key, which Qt leaves to the default button of a dialog
Button {
    id: root

    // Take the focus and show it, as if it came from the keyboard
    function takeFocus(): void {
        forceActiveFocus(Qt.TabFocusReason);
        // The button may already have the focus from the opening of the dialog, for another reason.
        focusReason = Qt.TabFocusReason;
    }

    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()
}
