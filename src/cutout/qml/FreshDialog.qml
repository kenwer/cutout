import QtQuick
import QtQuick.Dialogs

// Makes a new FileDialog or FolderDialog for each opening. Otherwise a FolderDialog ignores a new
// currentFolder, and a FileDialog starts at the files that were chosen in it last. Set currentFolder
// in Component.onCompleted: a binding would interrupt the user whenever its signal is emitted.
Loader {
    // The loader itself always counts as visible.
    readonly property bool dialogIsOpen: (item as FileDialog)?.visible || (item as FolderDialog)?.visible || false

    function open(): void {
        if (dialogIsOpen)
            return;
        active = false;
        active = true;
        (item as FileDialog)?.open();
        (item as FolderDialog)?.open();
    }

    active: false
}
