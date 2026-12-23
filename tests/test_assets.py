"""Images served from the laptop (plan 4.1 a–c): logo, photos and pictures."""
import json
import re

PAGES_PHOTOS = ["morning", "afternoon", "evening", "night", "habits", "tasks", "money"]


def test_logo_is_used_for_tab_home_screen_and_manifest(client):
    html = client.get("/").text
    assert re.search(r'rel="icon" href="/static/icons/logo-tile-32\.png\?v=\w{12}"', html)
    assert re.search(r'rel="apple-touch-icon" href="/static/icons/logo-tile-180\.png\?v=\w{12}"', html)
    assert "icon.svg" not in html and 'id="i-logo"' not in html  # The gold leaf is gone.
    for icon in json.loads(client.get("/manifest.webmanifest").text)["icons"]:
        r = client.get(icon["src"])
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_every_photo_exists_in_both_crops(client):
    for name in PAGES_PHOTOS:
        for crop in ("phone", "desktop"):
            r = client.get(f"/static/bg/{name}-{crop}.webp")
            assert r.status_code == 200 and r.headers["content-type"] == "image/webp", (name, crop)
            assert len(r.content) < 700_000


def test_pictures_keep_their_licence(client):
    assert client.get("/static/pictures/coin.png").status_code == 200
    assert "MIT License" in client.get("/static/pictures/LICENSE-fluent-emoji.txt").text
    assert "Unsplash" in client.get("/static/bg/CREDITS.md").text


def test_stylesheet_braces_balance():
    # One missing or extra "}" silently drops every rule after it (it happened once in 4.4a).
    import re
    from pathlib import Path
    css = (Path(__file__).parents[1] / "lifemanager" / "static" / "style.css").read_text(encoding="utf-8")
    depth = 0
    for ch in re.sub(r"/\*.*?\*/", "", css, flags=re.S):
        depth += {"{": 1, "}": -1}.get(ch, 0)
        assert depth >= 0, "a } with no matching {"
    assert depth == 0, "a { that is never closed"
