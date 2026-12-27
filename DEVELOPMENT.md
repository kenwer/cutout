# Development

<!--TOC-->

- [Run from source](#run-from-source)
- [Development commands](#development-commands)
- [Cutout model](#cutout-model)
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

## Cutout model
The model that computes the cutouts is not part of this repository, and the app cannot download it yet. Without it everything else works, and the test with the real model is skipped.

To use it, download [model.onnx](https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K/resolve/aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/onnx/model.onnx) (1.25 GB) after reading its [MIT license](https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K/blob/aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/LICENSE) and the [DINOv3 License](https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K/blob/aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/LICENSE-DINOv3.md). Save it, or a link to it, as `BiRefNet-V2-DIS5K.onnx` in this folder:

| Platform | Folder |
| --- | --- |
| macOS | `~/Library/Application Support/Cutout` |
| Windows | `%LOCALAPPDATA%\Cutout` |
| Linux | `$XDG_DATA_HOME/cutout`, by default `~/.local/share/cutout` |

The tests then also run the real model, which takes about 20 seconds and up to 18 GB of memory. Leave this out with `uv run poe test -m "not real_model"`.

On macOS, CoreML keeps a converted copy of the model (2.4 GB) in `~/Library/Caches/cutout/coreml`. macOS itself caches another 1.2 GB, for the packaged app in `~/Library/Caches/de.ken.cutout`. Both can be deleted at any time and are then made again.

## Build a standalone app
`uv run poe build` compiles the app with [Nuitka](https://nuitka.net) for the platform it runs on. It needs a C compiler: the Xcode Command Line Tools on macOS, Visual Studio with the C++ workload on Windows, or GCC and `patchelf` on Linux.

Check the image libraries, `onnxruntime` and zstd in the finished app with its `--self-test` option, on macOS:
```
dist/Cutout.app/Contents/MacOS/cutout-app --self-test
```
The files it reads are made by `tools/make_self_test_images.py` and `tools/make_self_test_model.py`.

The `--measure` option computes the mask of one photo twice with the [cutout model](#cutout-model), and prints the time and memory of each step. It only works on macOS so far. Like the app, it uses the GPU, or the CPU on Macs with less than 32 GB of memory. `--cpu` and `--gpu` choose one of them:
```
dist/Cutout.app/Contents/MacOS/cutout-app --measure photo.jpg --cpu
```
The memory is the "peak memory footprint" of `/usr/bin/time -l`, which includes memory of the GPU. 1 GB is 10^9 bytes. The first start takes longer, because CoreML converts the model.

The result is `dist/Cutout.app` on macOS and the folder `dist/Cutout` on Windows and Linux. The build has only been tested on macOS (Apple Silicon) so far. There are no installers yet.

## Code layout
| Path | Content |
| --- | --- |
| `src/cutout/core/` | Application logic, without Qt |
| `src/cutout/viewmodels/` | Classes that expose the core logic to QML |
| `src/cutout/qml/` | User interface |
| `tests/` | Tests, in the same structure as the code |
| `tools/` | Development scripts |
