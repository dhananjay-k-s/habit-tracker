"""WCAG 2.1 AA contrast for the colour tokens in style.css, light and dark (plan 2.12)."""
import re
from pathlib import Path

import pytest

CSS = (Path(__file__).parents[1] / "lifemanager" / "static" / "style.css").read_text(encoding="utf-8")


def tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block))


LIGHT = tokens(CSS.split("@media (prefers-color-scheme: dark)")[0])
DARK = {**LIGHT, **tokens(re.search(r"@media \(prefers-color-scheme: dark\) \{\s*:root \{(.*?)\}", CSS, re.S).group(1))}


def luminance(hex_color: str) -> float:
    def ch(c):
        c = int(c, 16) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(hex_color[i:i + 2]) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# (foreground, background, minimum): 4.5 for normal text, 3.0 for large/bold text and UI shapes.
PAIRS = [
    ("text", "bg", 4.5), ("text", "surface", 4.5),
    ("text-2", "bg", 4.5), ("text-2", "surface", 4.5), ("text-2", "sunken", 4.5),
    ("text-3", "bg", 4.5), ("text-3", "surface", 4.5), ("text-3", "surface-2", 4.5),
    ("accent", "surface", 4.5), ("accent", "bg", 4.5),          # links, "Today" due label
    ("on-accent", "accent", 4.5),                              # text on deep-gold fills
    ("on-fill", "fill", 4.5), ("on-fill", "fill-2", 4.5),      # gold buttons, ticked circles, + button
    ("danger", "surface", 4.5), ("danger", "bg", 4.5),         # overdue text, Delete
    ("good", "surface", 4.5),                                  # income amounts
    ("amber", "amber-soft", 4.5),                              # offline banner
    ("flame", "surface", 3.0),                                 # bold streak number + icon
    ("border-strong", "surface", 1.0),                         # decorative; shapes rely on icons/text
    ("accent", "sunken", 3.0),                                 # progress ring vs track (UI shape)
]


@pytest.mark.parametrize("mode,palette", [("light", LIGHT), ("dark", DARK)])
@pytest.mark.parametrize("fg,bg,minimum", PAIRS)
def test_contrast(mode, palette, fg, bg, minimum):
    r = ratio(palette[fg], palette[bg])
    assert r >= minimum, f"{mode}: --{fg} {palette[fg]} on --{bg} {palette[bg]} is {r:.2f}:1, needs {minimum}:1"


# ---- Habit colours (4.4a) -------------------------------------------------------
# The streak text is the habit's colour in dark mode and the colour mixed 50% with black
# in light mode (--hc-ink); a done tick is dark (#111) on the habit's colour.
APP = (Path(__file__).parents[1] / "lifemanager" / "static" / "app.js").read_text(encoding="utf-8")
HABIT_COLORS = re.findall(r'\["(#[0-9a-f]{6})", "\w+"\]', APP.split("const HABIT_COLORS")[1].split("];")[0])
DEFAULT_LOOK = "#d4af37"


def mix_black(hex_color: str) -> str:
    return "#" + "".join(f"{round(int(hex_color[i:i + 2], 16) / 2):02x}" for i in (1, 3, 5))


def test_all_nine_habit_colours_are_checked():
    assert len(HABIT_COLORS) == 9 and DEFAULT_LOOK in HABIT_COLORS


@pytest.mark.parametrize("color", HABIT_COLORS)
def test_habit_colour_streak_text_and_tick(color):
    for bg in ("surface", "surface-2"):
        assert ratio(color, DARK[bg]) >= 4.5, f"dark {color} on --{bg}"
        assert ratio(mix_black(color), LIGHT[bg]) >= 4.5, f"light {mix_black(color)} on --{bg}"
    assert ratio("#111111", color) >= 4.5  # The tick mark on a done habit.
