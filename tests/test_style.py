import re
from pathlib import Path

import pytest

CSS = (Path(__file__).parent.parent / "portfel/static/app.css").read_text(encoding="utf-8")


def tokens(selector):
    block = CSS.split(selector + " {", 1)[1].split("}", 1)[0]
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6});", block))


def luminance(color):
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("selector", ["\n:root", ':root[data-theme="dark"]'], ids=["jasny", "ciemny"])
@pytest.mark.parametrize("text", ["text", "text-2", "text-3"])
@pytest.mark.parametrize("surface", ["panel", "night", "nav-bg", "raised", "hover", "chosen"])
def test_gray_text_is_readable(selector, text, surface):
    colors = tokens(selector)
    low, high = sorted((luminance(colors[text]), luminance(colors[surface])))
    assert (high + 0.05) / (low + 0.05) >= 4.5
