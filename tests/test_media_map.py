"""Feature C: a photo, voice note or map link gets an honest answer instead of the menu."""
import pytest
from datetime import datetime
from app import agent, privacy, understand
from app.dates import IST
from tests.test_round13_14 import begin, send

NOW = datetime(2026, 12, 23, 10, tzinfo=IST)


def en(reply):
    return " ".join(getattr(r, "en", str(r)) for r in reply)


@pytest.mark.parametrize("text", ["<Media omitted>", "image omitted", "voice message", "IMG-20261226-WA0003.jpg",
                                  "PTT-20261226-WA0001.opus", "[sticker]", "[voice note]"])
def test_media_is_seen(text):
    assert understand.read(text, NOW) == {"media": True}


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_media_gets_an_honest_answer_and_the_open_question(store, tms, fake, lang):
    c, _ = begin(store, tms, fake, lang=lang, reason="CUSTOMER_NOT_AVAILABLE")
    reply = en(send(store, tms, c, "<Media omitted>"))
    assert "can't open photos" in reply and "3 days" in reply, reply
    assert agent.load(store, c)["unclear"] == 0


@pytest.mark.parametrize("text, link", [("https://maps.app.goo.gl/AbC123xyz", "https://maps.app.goo.gl/AbC123xyz"),
                                        ("here https://www.google.com/maps/place/x", "https://www.google.com/maps/place/x"),
                                        ("12.9716, 77.5946", "12.9716, 77.5946")])
def test_map_links_are_read(text, link):
    assert understand.read(text, NOW).get("map_link") == link


def test_other_links_are_not_map_links():
    assert "map_link" not in understand.read("https://example.com/maps/x", NOW)


def test_map_link_goes_to_the_rider_note(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    reply = en(send(store, tms, c, "https://maps.app.goo.gl/AbC123xyz"))
    assert "map link" in reply.lower() and "pincode" in reply.lower(), reply
    for t in ["Flat 7, Lake Road", "near Metro Mall", "560038", "yes", "tomorrow evening", "yes"]:
        send(store, tms, c, t)
    note = fake.ships["AWB0001"].get("last_note") or ""
    assert "maps.app.goo.gl/AbC123xyz" in note, fake.ships["AWB0001"]


def test_map_links_and_coordinates_are_masked():
    assert privacy.mask_text("go to https://maps.app.goo.gl/x1 or 12.9716, 77.5946") == "go to [link] or [location]"
    assert "[link]" in privacy.mask_address({"note": "Map: https://maps.app.goo.gl/x1"})["note"]


def test_stop_with_a_map_link_still_stops():
    assert understand.read("stop https://maps.app.goo.gl/x1", NOW).get("stop")
