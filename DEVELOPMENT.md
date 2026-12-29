# Development

<!--TOC-->

- [Run from source](#run-from-source)
- [Development commands](#development-commands)
- [Cutout model](#cutout-model)
- [Build the app and its installer](#build-the-app-and-its-installer)
- [GitHub workflows](#github-workflows)
- [Make a release](#make-a-release)
- [Code layout](#code-layout)

<!--TOC-->

## Run from source
Cutout needs [uv](https://docs.astral.sh/uv/) 0.14 or later, which also installs the right Python version. Run this in the project folder:
```
uv run poe run
```

## Development commands
| Command | Action |
| --- | --- |
| `uv run poe run` | Run the app |
| `uv run poe test` | Run the tests |
| `uv run poe lint` | Run all static checks |
| `uv run poe format` | Format and autofix Python and QML |
| `uv run poe gate` | Run all static checks and the tests |
| `uv run poe screenshot` | Render the main window to `build/screenshots` |
| `uv run poe build` | Build the app and its installer in `dist` |
| `uv run poe release --dry-run` | Show the steps of a [release](#make-a-release), without changing anything |

## Cutout model
The model that computes the cutouts is not part of this repository. The app offers to download it, or to copy it from a file. It is stored as `BiRefNet-V2-DIS5K.onnx` in this folder, which can also contain a link to it. The settings are in `settings.json` in the same folder:

| Platform | Folder |
| --- | --- |
| macOS | `~/Library/Application Support/Cutout` |
| Windows | `%LOCALAPPDATA%\Cutout` |
| Linux | `$XDG_DATA_HOME/cutout`, by default `~/.local/share/cutout` |

With the model in place, the tests also run it, which takes about 20 seconds and up to 8 GB of memory. Leave this out with `uv run poe test -m "not real_model"`. Without the model, this test is skipped.

The tests of the download and of the check for updates use a server on this computer. `tests/conftest.py` stops every connection of the tests to another one.

On macOS, the app rewrites the model in memory at every start, so that CoreML can run all of it on the GPU, see `core/coreml_model.py`. CoreML keeps a converted copy (1.25 GB) in `~/Library/Caches/cutout/coreml`. macOS itself caches another 0.6 GB, for the packaged app in `~/Library/Caches/de.ken.cutout`. Both can be deleted at any time and are then made again.

## Build the app and its installer
`uv run poe build` compiles the app with [Nuitka](https://nuitka.net) for the platform it runs on, and packs it into an installer:

| Platform | App in `dist` | Installer in `dist` |
| --- | --- | --- |
| macOS (arm64) | `Cutout.app` | `Cutout-macos-arm64.dmg` |
| Windows (x86_64) | `Cutout` | `Cutout-windows-x86_64-setup.exe` |
| Linux (x86_64) | `Cutout` | `Cutout-linux-x86_64.AppImage` |
| Linux (arm64) | `Cutout` | `Cutout-linux-aarch64.AppImage` |

It needs a C compiler: the Xcode Command Line Tools on macOS, Visual Studio with the C++ workload on Windows, or GCC on Linux. Windows also needs [Inno Setup](https://jrsoftware.org/isinfo.php) 6 (`winget install JRSoftware.InnoSetup`). On Linux, the tools for the AppImage are downloaded.

The installers are not signed. The AppImage was built on Ubuntu 24.04 and needs glibc 2.38 or later, but not `libfuse2`.

All pictures of the icon are made from `src/cutout/qml/icon.svg`, and the background of the DMG window from `packaging/dmg-background.svg`. The Windows installer is described in `packaging/cutout.iss`.

The names of the installers and of the app, the ID `de.ken.cutout`, the `AppId` and the mutex in `packaging/cutout.iss` must never change, because installed copies depend on them.

`tools/smoke_test_installer.py` installs the app from its installer and checks it. On Windows it installs, updates and uninstalls the app, so it refuses to start if there already is one. On a Mac it uses a temporary folder and opens a window for some seconds:
```
uv run --script tools/smoke_test_installer.py dist/Cutout-macos-arm64.dmg build/smoke-test
```

Check the image libraries, `onnxruntime`, zstd, the certificates for the download and the licenses of the model in the finished app with its `--self-test` option:

| Platform | Command |
| --- | --- |
| macOS | `dist/Cutout.app/Contents/MacOS/cutout-app --self-test` |
| Windows | `dist\Cutout\Cutout.exe --self-test` |
| Linux | `dist/Cutout/Cutout --self-test` |

The files it reads are made by `tools/make_self_test_images.py` and `tools/make_self_test_model.py`.

The `--measure` option computes the mask of one photo twice with the [cutout model](#cutout-model), and prints the time and memory of each step. It only works on macOS so far. Like the app, it uses the GPU. `--cpu` chooses the CPU instead:
```
dist/Cutout.app/Contents/MacOS/cutout-app --measure photo.jpg --cpu
```
The memory is the "peak memory footprint" of `/usr/bin/time -l`, which includes memory of the GPU. 1 GB is 10^9 bytes. The first start takes longer, because CoreML converts the model.

## GitHub workflows
| Workflow | Content |
| --- | --- |
| `test.yml` | Static checks and tests on all platforms |
| `build.yml` | Builds the app and its installer on all platforms. New jobs then install it with `tools/smoke_test_installer.py`, which on Windows also updates and uninstalls it. `tools/drive_app.py` uses the installed app with real key events on Windows and Linux, checks its commands and takes pictures, light and dark. This includes a real check for updates on GitHub, with any result. On Windows, it also tries photos in long paths, for which it changes settings of the system. For a [release](#make-a-release), it also adds the installers to it |

They run on `main` and for pull requests. To try a change before that, push it to a branch that starts only what you need, and delete the branch afterwards:

| Branch | Workflows |
| --- | --- |
| `tmp/<name>-test` | Test |
| `tmp/<name>-build` | Build |
| `tmp/<name>-all` | Both |

These branches leave out macOS, because GitHub often has no Mac for a long time. Run `uv run poe gate`, `uv run poe build` and `tools/smoke_test_installer.py` on a Mac instead. A new push to such a branch cancels its previous run. The installers and pictures are kept for 7 days.

## Make a release
`tools/release.py` needs the [GitHub CLI](https://cli.github.com), logged in with `gh auth login`. Run it in the main checkout:
```
uv run poe release --dry-run
uv run poe release
```
The first command only shows the steps, and what would stop the release. It can be run at any time. The second one asks before each step, and Enter means no:

1.  Check that `main` has no changes and contains everything from `integration` and from GitHub.
2.  Ask for the version and run the gate.
3.  Set the version in `pyproject.toml`, `uv.lock` and `CHANGELOG.md`, and commit it as `Bump version to X.Y.Z`. If you stop here, the files are put back.
4.  Push `main`, if it has not changed in the meantime, and wait for "Build" and "Test" on GitHub. This takes about 15 minutes, or 30 if GitHub has no Mac.
5.  Push the tag `vX.Y.Z` and publish the release. Its notes are the section of the changelog without the `[Dev]` entries.
6.  Offer to build the DMG on this Mac.

The release starts "Build" for the tag. It adds the installers after their smoke tests: those for Windows and Linux when all of them have passed, and the DMG separately. It never replaces a file that the release already has.

### If a release stops
Start the script again. Once the version is committed, it goes on from there and asks for no new version. It can also release that commit if `main` has newer ones.

If a check failed because of GitHub, first start its jobs again with `gh run rerun <run> --failed`. If it failed because of the code, move the entries in `CHANGELOG.md` back to `[Unreleased]`, remove the heading of the version, and commit this with the fix. The next start then asks for the version again, and the same one can be used.

### If GitHub has no Mac
GitHub cancels a job after about 15 minutes if it has no Mac for it. The script tells this from a real failure and asks if it should release without these checks. If you say yes, only the gate on your computer has tested the commit on macOS.

Mac users cannot update before the release has a DMG. There are two ways to add it later:

-   On a Mac with Apple silicon, build it from the commit of the tag:
    ```
    uv run poe release --dmg X.Y.Z
    ```
    This uses a temporary folder, so the checkout can have changes. It runs the smoke test, which opens the app for some seconds, and only then adds the DMG. Close Cutout before.
-   Let GitHub try again, see below.

### If a release misses a file
Start the build of its tag again. It builds everything, but only adds what is missing:
```
gh workflow run build.yml --ref vX.Y.Z
```
To repeat only the jobs that failed or got no Mac, use `gh run rerun <run> --failed`, within 7 days.

To replace a wrong file, publish a new version instead. Only delete a file from a release if its upload was cut off, and then start the build again.

## Code layout
| Path | Content |
| --- | --- |
| `src/cutout/core/` | Application logic, without Qt |
| `src/cutout/viewmodels/` | Classes that expose the core logic to QML |
| `src/cutout/qml/` | User interface |
| `tests/` | Tests, in the same structure as the code |
| `tools/` | Development scripts |
| `packaging/` | Files for the installers |
