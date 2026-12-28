"""Make the pictures for the installers from the SVG files."""

from pathlib import Path

from PIL import Image
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
ICON = ROOT / "src" / "cutout" / "qml" / "icon.svg"
DMG_BACKGROUND = ROOT / "packaging" / "dmg-background.svg"
# Every size is drawn on its own, which is sharper than making a large picture smaller.
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
ICNS_SIZES = (16, 32, 64, 128, 256, 512, 1024)


def draw(svg: Path, height: int) -> Image.Image:
    """Draw an SVG file in a height, with transparency."""
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise SystemExit(f"{svg} cannot be read")
    size = renderer.defaultSize()
    width = round(size.width() * height / size.height())
    image = QImage(width, height, QImage.Format.Format_RGBA8888)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    return Image.frombytes("RGBA", (width, height), bytes(image.constBits()))


def save_icon(target: Path) -> Path:
    """Write the icon of the app as .ico, .icns or .png, and return its path."""
    sizes = {".ico": ICO_SIZES, ".icns": ICNS_SIZES}.get(target.suffix, (256,))
    *smaller, largest = (draw(ICON, size) for size in sizes)
    if target.suffix == ".ico":
        largest.save(target, append_images=smaller, sizes=[(size, size) for size in sizes])
    else:
        largest.save(target, append_images=smaller)
    return target


def save_dmg_background(folder: Path) -> Path:
    """Write the background of the DMG window for normal and Retina displays."""
    # Text needs the fonts of the system, but no display.
    app = QGuiApplication.instance() or QGuiApplication(["pictures", "-platform", "offscreen"])
    target = folder / "background.png"
    for scale, name in ((1, target.name), (2, "background@2x.png")):
        # The resolution tells macOS that both have the same size in the window.
        draw(DMG_BACKGROUND, 430 * scale).convert("RGB").save(
            folder / name, dpi=(72 * scale, 72 * scale)
        )
    del app
    return target
