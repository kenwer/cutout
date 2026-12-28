import QtQuick
import QtQuick.Controls

// A menu that is wide enough for its texts. FluentWinUI3 cuts those that need more than 200 pixels.
Menu {
    width: {
        let widest = implicitWidth;
        for (let index = 0; index < count; ++index)
            widest = Math.max(widest, itemAt(index).implicitWidth + leftPadding + rightPadding);
        return Math.ceil(widest);
    }
}
