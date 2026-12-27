"""The licenses of the cutout model, which are not the license of the app. See ADR 0002."""

from dataclasses import dataclass
from pathlib import Path

_FOLDER = Path(__file__).parent / "licenses"


@dataclass(frozen=True)
class ModelLicense:
    """An unchanged copy of a license."""

    name: str
    source: str
    # When the copy was made
    date: str
    file_name: str

    def text(self) -> str:
        """Return the license as Markdown."""
        return (_FOLDER / self.file_name).read_text(encoding="utf-8")


# The page of Meta, https://ai.meta.com/resources/models-and-libraries/dinov3-license, still showed
# the version of August 14, 2025 on this date. It also requires to display "Built with DINOv3" when
# the model is passed on, so the app and the README do.
MODEL_LICENSES = (
    ModelLicense(
        "DINOv3 License",
        "https://github.com/facebookresearch/dinov3/blob/"
        "ffb4bb89c6558ca3244655c25a3955d01788b732/LICENSE.md",
        "2026-12-27",
        "DINOv3-LICENSE.md",
    ),
    ModelLicense(
        "MIT License of BiRefNet-V2",
        "https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K/blob/"
        "aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/LICENSE",
        "2026-12-27",
        "BiRefNet-V2-LICENSE.txt",
    ),
)


def license_text() -> str:
    """Return all licenses of the model as one Markdown text, each with its source and date."""
    return "\n\n---\n\n".join(
        f"**{license.name}**, copied on {license.date} from {license.source}\n\n{license.text()}"
        for license in MODEL_LICENSES
    )
