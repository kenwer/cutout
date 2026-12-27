# Changelog

## [Unreleased]

### Added

- Open a photo with a dialog or by dropping it on the window, zoom and pan it, and show it at 100%
- [Dev] Project scaffold with an empty main window
- [Dev] Standalone app build with Nuitka, tested on macOS
- [Dev] `--self-test` option that checks the image libraries in the packaged app
- [Dev] Photos are read upright and converted to 8 bit sRGB for the screen and the model
- [Dev] Cutout engine that finds the main object of a photo with BiRefNet, not used by the app yet
- [Dev] Cutouts can be cropped and saved as PNG without replacing other files, not used by the app yet
- [Dev] Session that holds many photos and decides which one is loaded and computed next, not used by the app yet
