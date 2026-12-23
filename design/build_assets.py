"""Builds the web page's images in lifemanager/static/ from the originals in design/.

Run after changing anything in design/:
    .venv\\Scripts\\python.exe design\\build_assets.py

Needs Pillow (requirements.txt). The server itself does not use Pillow.
- Photos  -> static/bg/<name>-phone.webp and <name>-desktop.webp, WebP at 80% quality
- Pictures -> static/pictures/<name>.png, 128 px, with the MIT licence beside them
- Logo    -> static/icons/: the tile (for dark surfaces and app icons) and the
             transparent mark (for light surfaces), at the sizes the page uses
"""

import shutil
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "design"
STATIC = ROOT / "lifemanager" / "static"


def photos() -> None:
    out = STATIC / "bg"
    out.mkdir(exist_ok=True)
    for src in sorted((DESIGN / "backgrounds").glob("*.jpg")):
        Image.open(src).convert("RGB").save(out / f"{src.stem}.webp", "WEBP", quality=80, method=6)
    shutil.copy2(DESIGN / "backgrounds" / "CREDITS.md", out / "CREDITS.md")


def pictures() -> None:
    out = STATIC / "pictures"
    out.mkdir(exist_ok=True)
    for src in sorted((DESIGN / "pictures").glob("*.png")):
        im = Image.open(src).convert("RGBA")
        im.thumbnail((128, 128), Image.LANCZOS)
        im.save(out / src.name, "PNG", optimize=True)
    shutil.copy2(DESIGN / "pictures" / "LICENSE-fluent-emoji.txt", out / "LICENSE-fluent-emoji.txt")


def icons() -> None:
    out = STATIC / "icons"
    out.mkdir(exist_ok=True)
    tile = Image.open(DESIGN / "logo" / "logo-icon-1024.png").convert("RGB")
    for size in (32, 96, 180, 512):
        tile.resize((size, size), Image.LANCZOS).save(out / f"logo-tile-{size}.png", "PNG", optimize=True)
    mark = Image.open(DESIGN / "logo" / "logo-transparent.png").convert("RGBA")
    mark.resize((96, 96), Image.LANCZOS).save(out / "logo-mark-96.png", "PNG", optimize=True)


if __name__ == "__main__":
    photos()
    pictures()
    icons()
    total = sum(f.stat().st_size for d in ("bg", "pictures", "icons") for f in (STATIC / d).iterdir())
    print(f"Built images in {STATIC}: {total / 1e6:.1f} MB")
