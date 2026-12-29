# Changelog

## [Unreleased]

### Added

- Open photos with a dialog or by dropping them on the window, zoom and pan them, and show them at 100%
- Cutouts of all photos are computed in the background, and a list shows the status of each photo
- Inspect a cutout on a checkerboard, white or black, and hold a button or the key O to compare it with the original
- Export all cutouts as PNG, cropped or with the full dimensions of the photo, with a summary of the failures
- All Macs compute the cutouts on the GPU, which takes about 1 second per photo and up to 4 GB of memory
- HEIF photos that describe their colors without an ICC profile, such as HLG, PQ and Display P3, have the right colors on the screen and in the PNG
- The app downloads the cutout model after you have accepted its licenses, or copies it from a file
- Folders can be dropped on the window or added with "Add folder...", which adds all photos in them
- Cmd+A selects all files in the file dialogs on macOS
- The status line says how many photos were added, and how many were already in the list
- A menu bar with all commands and their shortcuts
- "About" shows the version, the source of the cutout model and its licenses
- Buttons, menu commands and shortcuts to zoom in and out
- A right click on a photo in the list opens a menu that shows its file in the file manager, copies its name or clears the list. The new commands are also in the Edit menu
- Installers for macOS, Windows and Linux, which need no admin rights. Uninstalling on Windows also removes the cutout model
- An icon, which is also shown in "About"
- The app looks for a newer version at each start and shows it in the status line, with the changes and a link to the download page. "Check for updates at start" in the Help menu switches this off
- [Dev] Project scaffold with an empty main window
- [Dev] Standalone app build with Nuitka for macOS, Windows and Linux
- [Dev] GitHub tests and builds the app on all platforms, installs it from its installer, and uses it with real key events on Windows and Linux
- [Dev] A script releases a version on GitHub, which then builds the installers and adds them after their smoke tests
- [Dev] `--self-test` option that checks the image libraries, `onnxruntime` and zstd in the packaged app
- [Dev] `--measure` option that prints the time and memory for one cutout, on macOS
- [Dev] Photos are read upright and converted to 8 bit sRGB for the screen and the model
- [Dev] The tests cannot connect to other computers
- [Dev] Cutout engine that finds the main object of a photo with BiRefNet
- [Dev] Cutouts can be cropped and saved as PNG without replacing other files
- [Dev] Session that holds many photos and decides which one is loaded and computed next

### Changed

- The controls for looking at the photo are directly above it. Photos are added and exported from the File menu, and an empty window says so in a subtle text
- The name of the current photo is in the status line, and the list of photos can be made wider
- While an export runs, the status line shows a progress bar and a red button that cancels it
- The selected photo has the highlight color of the system, and the area around the photo is a neutral gray
- The smallest window is now 640 x 400
- The status line is lower on macOS
- The list shows more photos at once
- Buttons, dialogs and colors look native on macOS, Windows and Linux
- "Add photos..." and "Add folder..." start in the folder of the last photos, and the export dialog in the last export folder
- Clearer messages: how many PNGs already exist, how many photos were not exported because of canceling, the name of the export folder, and a missing model only once
- Failed photos that are opened again stay counted as failed until their new result is there
- [Dev] Reading HEIF photos needs slightly less memory

### Fixed

- The arrow keys work in dialogs on macOS and in the open menus on Windows and Linux, and change the size in the export options
- Photos appear in the list at once after dropping many files on macOS, instead of after some seconds
- The icons of dropped files no longer fly back to Finder, as if the drop had been refused
- Photos and export folders with a path of more than 260 characters work on Windows, also when they are dropped, and keep their real names
- A file name that is too long for Windows gives this as the reason, instead of "Invalid argument"
- [Dev] The check of the packaged app on Windows sets the path in the file dialog at once, because typing it could lose keys
- A failed photo is read again when it is opened again, also if its file was replaced while it was on the screen
