"""Round 62 (YY1 to YY4): the four misses of the tester's final unseen set, by rule."""
import pytest
from datetime import datetime
from app import understand
from app.dates import IST

NOW = datetime(2026, 12, 23, 10, tzinfo=IST)


@pytest.mark.parametrize("text", ["i dont have cash, can i pay on phone", "pay by phone", "phone pe pay karunga", "can i pay using my mobile"])
def test_paying_by_phone_is_paying_online(text):
    assert understand.read(text, NOW).get("prepaid"), text


@pytest.mark.parametrize("text, day", [("after 3 days", 3), ("in 2 days", 2), ("2 din baad", 2), ("3 दिन बाद", 3),
                                       ("3 நாள் கழிச்சு", 3), ("after 3 days evening", 3)])
def test_after_n_days_is_a_day_not_afternoon(text, day):
    got = understand.read(text, NOW)
    assert got.get("day") == day and got.get("slot") != "afternoon", (text, got)


def test_after_a_clock_time_is_still_a_slot():
    assert understand.read("after 3", NOW).get("slot") == "afternoon"
    assert understand.read("come after 5", NOW).get("slot") == "evening"


def test_tamil_ask_for_a_person():
    assert understand.read("ஒருத்தர் கிட்ட பேசணும்", NOW).get("handoff") == "asked_for_person"


@pytest.mark.parametrize("text", ["mujhe pareshan mat karo band karo ye msgs", "band karo ye messages"])
def test_band_karo_before_messages_is_stop(text):
    assert understand.read(text, NOW).get("stop"), text


def test_band_karo_about_something_else_is_not_stop():
    assert not understand.read("gate band karo aur parcel de do", NOW).get("stop")


@pytest.mark.parametrize("text", ["msg karke batana, dukaan band hai aaj. kal subah", "message kar dena, office band hoga kal, parso aana",
                                  "message band mat karo, kal shaam ko aao", "मैसेज बंद मत करना", "messages aana band ho gaya kya? kal bhejo",
                                  "bus stop pe message karna", "full stop message"])
def test_band_as_a_state_or_turned_round_is_never_a_stop(text):
    assert not understand.read(text, NOW).get("stop"), text


@pytest.mark.parametrize("text", ["message band karo", "msgs band kar do please", "band karo messages", "मैसेज भेजना बंद कर दीजिए",
                                  "ab message band karo, dukaan band hai", "please stop these messages", "stop bhejna band karo"])
def test_a_clear_order_to_stop_still_stops(text):
    assert understand.read(text, NOW).get("stop"), text


def test_updates_wanted_beside_a_stop_word_asks():
    got = understand.read("msg mat bhejna band, updates chahiye", NOW)
    assert not got.get("stop")


def test_the_end_note_asks_to_pay_after_a_switch_to_paying_online():
    page = open("app/static/chat.html", encoding="utf-8").read()
    assert "data.pays_by_link ? words().donePay : words().done" in page
