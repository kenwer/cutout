# Development

<!--TOC-->

- [Run from source](#run-from-source)
- [Development commands](#development-commands)
- [Cutout model](#cutout-model)
- [Build a standalone app](#build-a-standalone-app)
- [GitHub workflows](#github-workflows)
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

## Cutout model
The model that computes the cutouts is not part of this repository. The app offers to download it, or to copy it from a file. It is stored as `BiRefNet-V2-DIS5K.onnx` in this folder, which can also contain a link to it:

| Platform | Folder |
| --- | --- |
| macOS | `~/Library/Application Support/Cutout` |
| Windows | `%LOCALAPPDATA%\Cutout` |
| Linux | `$XDG_DATA_HOME/cutout`, by default `~/.local/share/cutout` |

With the model in place, the tests also run it, which takes about 20 seconds and up to 8 GB of memory. Leave this out with `uv run poe test -m "not real_model"`. Without the model, this test is skipped.

The tests of the download use a server on this computer. `tests/conftest.py` stops every connection of the tests to another one.

On macOS, the app rewrites the model in memory at every start, so that CoreML can run all of it on the GPU, see `core/coreml_model.py`. CoreML keeps a converted copy (1.25 GB) in `~/Library/Caches/cutout/coreml`. macOS itself caches another 0.6 GB, for the packaged app in `~/Library/Caches/de.ken.cutout`. Both can be deleted at any time and are then made again.

## Build a standalone app
`uv run poe build` compiles the app with [Nuitka](https://nuitka.net) for the platform it runs on. It needs a C compiler: the Xcode Command Line Tools on macOS, Visual Studio with the C++ workload on Windows, or GCC on Linux.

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

The result is `dist/Cutout.app` on macOS and the folder `dist/Cutout` on Windows and Linux. There are no installers yet. The build is tested on macOS (arm64), Windows (x86_64) and Ubuntu 24.04 (x86_64 and arm64). The Linux app needs glibc 2.38 or later.

## GitHub workflows
| Workflow | Content |
| --- | --- |
| `test.yml` | Static checks and tests on all platforms |
| `build.yml` | Builds the app on all platforms and runs its self-test. `tools/drive_app.py` then uses it with real key events on Windows and Linux, checks its commands and takes pictures, light and dark |

They run on `main` and for pull requests. To try a change before that, push it to a branch that starts only what you need, and delete the branch afterwards:

| Branch | Workflows |
| --- | --- |
| `tmp/<name>-test` | Test |
| `tmp/<name>-build` | Build |
| `tmp/<name>-all` | Both |

These branches leave out macOS, because GitHub often has no Mac for a long time. Run `uv run poe gate`, `uv run poe build` and the self-test on a Mac instead. A new push to such a branch cancels its previous run. The apps and pictures are kept for 7 days.

## Code layout
| Path | Content |
| --- | --- |
| `src/cutout/core/` | Application logic, without Qt |
| `src/cutout/viewmodels/` | Classes that expose the core logic to QML |
| `src/cutout/qml/` | User interface |
| `tests/` | Tests, in the same structure as the code |
| `tools/` | Development scripts |
