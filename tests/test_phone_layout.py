"""Small checks that the two pages stay usable on a phone.

These can't replace looking at a real phone, but they catch the usual
breakages: a missing viewport line, fields under 16px (iPhones zoom in on
them), and long codes that push the page sideways.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def page(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_both_pages_size_to_the_phone():
    for name in ("console.html", "chat.html"):
        assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in page(name)


def test_chat_box_is_16px_so_iphones_do_not_zoom():
    assert re.search(r"input \{[^}]*font-size:16px", page("chat.html"))


def test_console_fields_are_16px_on_phones():
    css = page("console.html")
    phone = css[css.index("@media (max-width: 600px)"):]
    assert re.search(r"input, select, textarea \{ font-size:16px; \}", phone)


def test_long_words_wrap_instead_of_widening_the_page():
    assert "overflow-wrap:anywhere" in page("chat.html")
    css = page("console.html")
    assert re.search(r"\.msg \{[^}]*overflow-wrap:anywhere", css)
    assert re.search(r"\.box \{[^}]*overflow-x:auto", css)     # wide tables scroll inside their box


def test_hidden_always_wins():
    """Bug found in the screen review: after login the login box stayed on
    screen, because "#login { display:flex }" beat the hidden attribute."""
    for name in ("console.html", "chat.html"):
        assert "[hidden] { display:none !important; }" in page(name)
