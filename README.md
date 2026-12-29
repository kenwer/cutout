# Cutout
Remove background in photos.

<!--TOC-->

- [About](#about)
- [Features (planned)](#features-planned)
- [Installation](#installation)
- [Updates](#updates)
- [Requirements](#requirements)
- [Development](#development)
- [Changelog](#changelog)
- [Acknowledgements](#acknowledgements)
- [License](#license)

<!--TOC-->

## About
Cutout is a desktop application for macOS, Windows and Linux that will separate the object in a photo from its background. It is made for scientists who need cutouts of specimens (e.g. for identification sheets and publications).

## Features (planned)
-   **Local processing:** Photos never leave your computer, and the app works without an internet connection. It only uses the internet to download the AI model once (1.25 GB), after asking you, and to look for [updates](#updates), which you can switch off.
-   **Open photos in batches:** JPEG, PNG, TIFF and HEIF, including 10-bit HEIF.
-   **Automatic cutouts:** Computed in the background, with soft edges and at the full size of the photo. See-through parts such as clear fins are cut out as solid.
-   **Inspection:** Zoom in on a cutout, view it on a checkerboard, white or black background, and compare it with the original photo.
-   **PNG export:** Pixels are not resampled, and bit depth, color profile and DPI are preserved. 10-bit photos are written as 16-bit PNGs. The original photos are never changed.

## Installation
Download the file for your computer from the [releases page](https://github.com/kenwer/cutout/releases). No admin rights are needed.

| Computer | File |
| --- | --- |
| Mac with Apple silicon, macOS 14 or later | `Cutout-macos-arm64.dmg` |
| Windows 10 or 11 (x86_64) | `Cutout-windows-x86_64-setup.exe` |
| Linux on Intel or AMD | `Cutout-linux-x86_64.AppImage` |
| Linux on ARM | `Cutout-linux-aarch64.AppImage` |

The files are added to a release one after the other. If yours is missing, try again later or take the previous release.

To update Cutout, install the new version in the same way. The AI model and your photos stay where they are. See [Updates](#updates) for how you learn about new versions.

**Cutout is not signed.** Certificates from Apple and Microsoft cost money, so macOS and Windows cannot tell who made the app, and warn you or block it. They do this with every unsigned app, also with harmful ones. So only go on if you trust this project and have downloaded the file from the page above. On a managed computer, your IT department may have to allow it.

### macOS
1.  Open the DMG and drag Cutout to the Applications folder.
2.  Open Cutout. macOS says that it cannot check the app for malicious software. Click "Done", not "Move to Trash".
3.  Open System Settings, click "Privacy & Security" and scroll down to "Security". Click "Open Anyway" next to the message about Cutout. The button is only there for about an hour after step 2.
4.  Confirm that you want to open it, and enter your password.

After that, Cutout opens normally. macOS may ask again for a new version. These are the steps of [Apple](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac) for macOS 27. Since macOS 15, a right click and "Open" no longer gets around the warning.

### Windows
1.  Your browser may say that the file isn't commonly downloaded. In Edge, point to the file in the list of downloads, open the "..." menu and choose "Keep", then "Show more" and "Keep anyway".
2.  Open the file. If Windows says "Windows protected your PC", click "More info" and then "Run anyway".
3.  Follow the installer. Cutout is then in the Start menu.

If Windows says that Smart App Control has blocked the file, there is no "Run anyway". Smart App Control is on by default on some computers with Windows 11, and [Microsoft](https://support.microsoft.com/windows/smart-app-control-faq-285ea03d-fa88-4d56-882e-6698afdb7003) offers no exception for a single app. You could only switch it off for all apps, in Windows Security under "App & browser control". This makes your computer less protected, and only up to date versions of Windows 11 let you switch it on again without a new installation of Windows. If you do not want this, Cutout cannot run on that computer.

### Linux
The AppImage needs a distribution from 2024 or later, such as Ubuntu 24.04, Debian 13 or Fedora 40. Make it executable and start it:
```
chmod +x Cutout-linux-*.AppImage
./Cutout-linux-*.AppImage
```
There is no warning, but also no installation: the app is this one file, and it does not appear in the app menu.

## Updates
At each start, Cutout asks GitHub for the list of its versions. If there is a newer one for your computer, the status line says so. A click on it shows what is new and leads to the download page. Nothing is downloaded or installed without you. "Check for updates..." in the Help menu does the same at any time.

GitHub sees your IP address, as with every page you open there, and can tell from the requested address that it is about Cutout. The request contains nothing else about you, your photos, your system or the version you have.

To switch this off, open the Help menu and remove the check mark of "Check for updates at start". Everything else works without it.

## Requirements
The model needs 1.25 GB of disk space. Macs need another 1.9 GB for a converted copy. For a computer without internet access, download [model.onnx](https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K/resolve/aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/onnx/model.onnx) elsewhere and choose this file in the app.

Macs compute the cutouts on the GPU, which takes about 1 second per photo on an M4 Pro, and the app needs up to 4 GB of memory. Other computers use the CPU, which takes about 5 seconds on a fast computer and 8 GB, or somewhat more with many photos. Cutout has not been tested on Macs with less than 48 GB and on other computers with 16 GB yet.

## Development
For instructions on how to run the application from source, and for the development commands and code layout, please see the [DEVELOPMENT.md](DEVELOPMENT.md) file.

## Changelog
The changelog can be found at the [CHANGELOG page](CHANGELOG.md).

## Acknowledgements
Many thanks to the people behind the projects Cutout builds on:

- [Qt](https://www.qt.io/) / [PySide6](https://doc.qt.io/qtforpython/)
- [Python](https://www.python.org)
- [libvips](https://www.libvips.org) / [pyvips](https://github.com/libvips/pyvips)
- [pillow-heif](https://github.com/bigcat88/pillow_heif) / [libheif](https://github.com/strukturag/libheif)
- [Nuitka](https://nuitka.net)
- [BiRefNet](https://github.com/ZhengPeng7/BiRefNet-V2) and [DINOv3](https://ai.meta.com/dinov3/), the AI model that computes the cutouts. Built with DINOv3.
- [uv](https://docs.astral.sh/uv/)

## License
This project is licensed under the AGPL-3.0-or-later license. See the [LICENSE](LICENSE) file for the full text.

The AI model is not part of this project and is not covered by the AGPL. The app downloads [BiRefNet-V2-DIS5K](https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K) separately, after you have accepted its licenses. It is under the MIT license and the [DINOv3 License](https://ai.meta.com/resources/models-and-libraries/dinov3-license), which forbids some uses, such as military ones, and requires an acknowledgement in publications of research that used the model.
