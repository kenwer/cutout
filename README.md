# Cutout
Remove background in photos.

<!--TOC-->

- [About](#about)
- [Features (planned)](#features-planned)
- [Requirements](#requirements)
- [Development](#development)
- [Changelog](#changelog)
- [Acknowledgements](#acknowledgements)
- [License](#license)

<!--TOC-->

## About
Cutout is a desktop application for macOS, Windows and Linux that will separate the object in a photo from its background. It is made for scientists who need cutouts of specimens (e.g. for identification sheets and publications).

## Features (planned)
-   **Local processing:** Photos never leave your computer, and the app works without an internet connection. Only the AI model has to be downloaded once (1.25 GB), or added from a file. The app asks before.
-   **Open photos in batches:** JPEG, PNG, TIFF and HEIF, including 10-bit HEIF.
-   **Automatic cutouts:** Computed in the background, with soft edges and at the full size of the photo. See-through parts such as clear fins are cut out as solid.
-   **Inspection:** Zoom in on a cutout, view it on a checkerboard, white or black background, and compare it with the original photo.
-   **PNG export:** Pixels are not resampled, and bit depth, color profile and DPI are preserved. 10-bit photos are written as 16-bit PNGs. The original photos are never changed.


## Requirements
The model needs 1.25 GB of disk space. Macs with 32 GB of memory or more need another 3.65 GB for a converted copy. For a computer without internet access, download [model.onnx](https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K/resolve/aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/onnx/model.onnx) elsewhere and choose this file in the app.

The cutouts need a lot of memory. Macs with 32 GB or more compute them on the GPU, which takes 1 to 2 seconds per photo and up to 21 GB. Macs with less memory and other computers use the CPU, which takes about 5 seconds on a fast Mac and 8 GB, or somewhat more with many photos. Cutout has not been tested on computers with 16 GB yet.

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
