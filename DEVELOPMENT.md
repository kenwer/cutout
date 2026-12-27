# Development

<!--TOC-->

- [Run from source](#run-from-source)
- [Development commands](#development-commands)
- [Build a standalone app](#build-a-standalone-app)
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
| `uv run poe build` | Build a standalone app in `dist` |

## Build a standalone app
`uv run poe build` compiles the app with [Nuitka](https://nuitka.net) for the platform it runs on. It needs a C compiler: the Xcode Command Line Tools on macOS, Visual Studio with the C++ workload on Windows, or GCC and `patchelf` on Linux.

Check the image libraries in the finished app with its `--self-test` option, on macOS:
```
dist/Cutout.app/Contents/MacOS/cutout-app --self-test
```

The result is `dist/Cutout.app` on macOS and the folder `dist/Cutout` on Windows and Linux. The build has only been tested on macOS (Apple Silicon) so far. There are no installers yet.

## Code layout
| Path | Content |
| --- | --- |
| `src/cutout/core/` | Application logic, without Qt |
| `src/cutout/viewmodels/` | Classes that expose the core logic to QML |
| `src/cutout/qml/` | User interface |
| `tests/` | Tests, in the same structure as the code |
| `tools/` | Development scripts |
