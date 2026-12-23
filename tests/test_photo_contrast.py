"""Text stays readable over the page photos (plan 4.1c, WCAG 2.1 AA).

For every photo and crop, the brightest and the darkest areas are found after a
blur (a 64-pixel box, about what the frosted glass sees). The colour behind
the text is then worked out the way the browser stacks it: photo, then the veil
(--veil), then for cards the glass (--glass). Text on a card, and text that
sits on the photo itself (headings, labels), must pass in both modes.
"""
import re
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image")

from tests.test_contrast import CSS, DARK, LIGHT, luminance, ratio  # noqa: E402

BG = Path(__file__).parents[1] / "lifemanager" / "static" / "bg"
RGBA = r"rgb\((\d+) (\d+) (\d+) / ([\d.]+)\)"


def rgba_tokens(block: str) -> dict[str, tuple]:
    return {k: (int(r), int(g), int(b), float(a)) for k, r, g, b, a in re.findall(r"--([\w-]+):\s*" + RGBA, block)}


LIGHT_A = rgba_tokens(CSS.split("@media (prefers-color-scheme: dark)")[0])
DARK_A = {**LIGHT_A, **rgba_tokens(re.search(r"@media \(prefers-color-scheme: dark\) \{\s*:root \{(.*?)\}", CSS, re.S).group(1))}


def over(top: tuple, below: tuple) -> tuple:
    r, g, b, a = top
    return tuple(round(a * c + (1 - a) * u) for c, u in zip((r, g, b), below))


def hexc(c: tuple) -> str:
    return "#" + "".join(f"{v:02x}" for v in c)


def extremes(path: Path) -> list[tuple]:
    im = Image.open(path).convert("RGB")
    small = im.resize((max(1, im.width // 64), max(1, im.height // 64)), Image.BOX)
    px = list(small.get_flattened_data()) if hasattr(small, "get_flattened_data") else list(small.getdata())

    key = lambda p: luminance(hexc(p))  # noqa: E731
    return [max(px, key=key), min(px, key=key)]


PHOTOS = sorted(BG.glob("*.webp"))
CARD_TEXT = [("text", 4.5), ("text-2", 4.5), ("text-3", 4.5), ("accent", 4.5), ("danger", 4.5), ("good", 4.5), ("flame", 3.0)]


@pytest.mark.parametrize("mode,hexes,alphas", [("light", LIGHT, LIGHT_A), ("dark", DARK, DARK_A)])
@pytest.mark.parametrize("photo", PHOTOS, ids=lambda p: p.stem)
def test_text_is_readable_over_the_photo(photo, mode, hexes, alphas):
    assert "veil" in alphas and "glass" in alphas, "CSS must define --veil and --glass as rgb(r g b / a)"
    problems = []
    for area in extremes(photo):
        veiled = over(alphas["veil"], area)
        card = over(alphas["glass"], veiled)
        for token, need in CARD_TEXT:
            r = ratio(hexes[token], hexc(card))
            if r < need:
                problems.append(f"card --{token} {r:.2f}:1 over {area}")
        # Headings and labels placed straight on the photo use --text.
        r = ratio(hexes["text"], hexc(veiled))
        if r < 4.5:
            problems.append(f"on-photo --text {r:.2f}:1 over {area}")
    assert not problems, f"{mode} {photo.name}: " + "; ".join(problems)


def test_all_photos_checked():
    assert len(PHOTOS) == 14
