"""Quick replies on the customer's chat page: which ones show, and that each
one is text the agent already understands (they go through the same agent)."""
from datetime import datetime
from pathlib import Path

import pytest

from app.dates import IST
from app.understand import read
from tests.test_step7 import _start, site  # noqa: F401  (pytest fixture)

NOW = datetime(2026, 12, 23, 10, tzinfo=IST)
PAGE = (Path(__file__).resolve().parent.parent / "app" / "static" / "chat.html").read_text(encoding="utf-8")

# The words on the buttons, per language, exactly as chat.html has them.
WORDS = {
    "en": ("Tomorrow", "Day after tomorrow", "Morning", "Afternoon", "Evening", "Yes", "No"),
    "hinglish": ("Kal", "Parso", "Subah", "Dopahar", "Shaam", "Haan", "Nahi"),
    "hi": ("कल", "परसों", "सुबह", "दोपहर", "शाम", "हाँ", "नहीं"),
    "ta": ("நாளை", "நாளை மறுநாள்", "காலை", "மதியம்", "மாலை", "ஆம்", "இல்லை"),
}


@pytest.mark.parametrize("lang", WORDS)
def test_every_button_is_understood_by_the_agent(lang):
    tomorrow, dayafter, morning, afternoon, evening, yes, no = WORDS[lang]
    for word in WORDS[lang]:
        assert f'"{word}"' in PAGE                       # the page really shows this word
    assert read(tomorrow, NOW).get("day") == 1 and read(dayafter, NOW).get("day") == 2
    assert [read(w, NOW).get("slot") for w in (morning, afternoon, evening)] == ["morning", "afternoon", "evening"]
    assert read(yes, NOW).get("yes") and not read(yes, NOW).get("no")
    assert read(no, NOW).get("no") and not read(no, NOW).get("yes")


def test_buttons_follow_the_conversation(site):  # noqa: F811
    browser, store, tms, fake = site
    token = _start(store, tms)["chat_token"]
    _, view = browser.call("GET", f"/api/chat/{token}")
    assert view["suggest"] == ["day", "slot"]            # opening: when should we come?
    _, view = browser.call("POST", f"/api/chat/{token}/messages", {"text": "Shaam"})
    assert view["suggest"] == ["day"]                    # slot known, day missing
    _, view = browser.call("POST", f"/api/chat/{token}/messages", {"text": "Kal"})
    assert view["suggest"] == ["yes", "no"]              # the plan waits for yes
    _, view = browser.call("POST", f"/api/chat/{token}/messages", {"text": "Haan"})
    assert view["suggest"] == [] and fake.bookings("AWB0001") == 1


def test_typing_box_stays(site):  # noqa: F811
    assert '<input id="text"' in PAGE and "typing" in PAGE
