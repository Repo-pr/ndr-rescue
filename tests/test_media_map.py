"""Feature C: a photo, voice note or map link gets an honest answer instead of the menu."""
import pytest
from datetime import datetime
from app import agent, privacy, understand
from app.dates import IST
from tests.test_after_booking import begin, send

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
                                        ("12.9716, 77.5946", "12.9716,77.5946")])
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


# Round 58 (VV1 to VV4)
@pytest.mark.parametrize("text", ["<Media omitted> STOP", "photo.jpg stop", "IMG-1.jpg STOP", "[photo] stop messaging me"])
def test_a_caption_beside_a_photo_is_read(text):
    assert understand.read(text, NOW).get("stop"), text


@pytest.mark.parametrize("text", ["https://google.a.ru/maps/x", "https://maps.google.x.co/x", "https://evil.example/?u=https://maps.google.com/x",
                                  "evil.example/?u=https://maps.google.com/x", "http://maps.google.com/x", "https://u:p@maps.google.com/x",
                                  "https://maps.google.com:8443/x", "https://goo.gl/abc", "https://google.com.evil.in/maps/x"])
def test_look_alike_map_links_are_refused_and_never_an_address(text):
    got = understand.read(text, NOW)
    assert "map_link" not in got and "address_line" not in got and "address" not in got, (text, got)


@pytest.mark.parametrize("text", ["Rs 12.5000, 77.5000", "51.5074, -0.1278", "₹12.5000, 77.5000"])
def test_coordinates_outside_india_or_money_are_not_a_map(text):
    assert "map_link" not in understand.read(text, NOW)


def test_voice_message_in_brackets():
    assert understand.read("[Voice message]", NOW) == {"media": True}


def test_map_link_after_the_booking_is_not_promised(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    reply = en(send(store, tms, c, "https://maps.app.goo.gl/AbC123xyz"))
    assert "already booked" in reply and "goes to the rider" not in reply, reply
    send(store, tms, c, "4")
    assert agent.load(store, c)["state"] == "human"


def test_a_long_link_is_never_cut(store, tms, fake):
    long_link = "https://www.google.com/maps/place/Some+Long+Place+Name/@12.9716,77.5946,17z/data=" + "x" * 150
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    reply = en(send(store, tms, c, long_link))
    assert "goes to the rider" in reply, reply
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes")
    note = fake.ships["AWB0001"].get("last_note") or ""
    assert "Map: 12.9716,77.5946" in note and "data=" not in note, note


def test_a_long_link_with_no_coordinates_says_so(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    reply = en(send(store, tms, c, "https://www.google.com/maps/place/" + "y" * 200))
    assert "couldn't pass this map link on" in reply


def test_yes_with_a_map_link_books(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_NOT_AVAILABLE")
    send(store, tms, c, "tomorrow evening")
    send(store, tms, c, "yes https://maps.app.goo.gl/AbC123xyz")
    assert fake.bookings("AWB0001") == 1


def test_my_location_is_not_saved_in_the_address():
    got = understand.read("my location https://maps.app.goo.gl/AbC123xyz flat 12 Rose Apartments near city mall 560038", NOW)
    assert got["address"]["line1"] == "flat 12 Rose Apartments" and got["map_link"].endswith("AbC123xyz"), got


@pytest.mark.parametrize("text, ok", [("https://maps.google.com/url?q=https://evil.example", False), ("https://maps.google.com/maps?q=x", True),
                                      ("https://maps.google.com/?q=12.97,77.59", True), ("https://maps.google.com/place/x", True),
                                      ("https://maps.google.com/?q=evil", False)])
def test_maps_google_paths(text, ok):
    assert ("map_link" in understand.read(text, NOW)) is ok, text
