import base64

from lifemanager.token_qr import png_base64, read_token


def test_reads_only_the_lm_token_line(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nLM_TOKEN= abc-123 \n# LM_TOKEN=commented\n", encoding="utf-8")
    assert read_token(env) == "abc-123"


def test_qr_is_a_png():
    assert base64.b64decode(png_base64("fake-token-for-test")).startswith(b"\x89PNG")
