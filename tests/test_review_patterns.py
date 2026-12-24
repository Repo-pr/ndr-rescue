"""The 10 patterns from the hidden review (71/86), 5+ new chats each, in
English, Hinglish, Hindi script and Tamil (script and English letters).

'Now' is Wed 23 Dec 2026, 10 AM IST: +1 = Thu 24, +2 = Fri 25, +3 = Sat 26.
"""
import pytest

from app import agent
from app.understand import read
from app.dates import IST
from datetime import datetime
from tests.test_agent import begin, conv, say

NOW = datetime(2026, 12, 23, 10, tzinfo=IST)


def r(text):
    return read(text, NOW)


def plan(store, c):
    return conv(store, c)["plan"] or {}


# ---------------------------------------------------------------- 1. never guess a day or slot
@pytest.mark.parametrize("text,has", [
    ("tomorrow please", "date"),
    ("kal aa jao", "date"),
    ("कल आइए", "date"),
    ("நாளை வாருங்கள்", "date"),
    ("evening please", "slot"),
    ("shaam ko aana", "slot"),
    ("शाम को भेजिए", "slot"),
    ("மாலை வாருங்கள்", "slot"),
])
def test_never_fills_in_a_missing_day_or_slot(store, tms, fake, text, has):
    c, _ = begin(store, tms, fake)
    say(store, tms, c, text)
    p = plan(store, c)
    assert p.get(has) and not p.get("slot" if has == "date" else "date")   # the missing part stays missing
    assert conv(store, c)["state"] != "confirm"                            # nothing to say yes to yet
    say(store, tms, c, "yes")
    assert fake.writes_sent() == 0


def test_after_asking_for_the_slot_the_answer_completes_the_plan(store, tms, fake):
    c, _ = begin(store, tms, fake)
    say(store, tms, c, "kal aa jao")
    say(store, tms, c, "shaam")
    assert plan(store, c) == {"action": "reattempt", "date": "2026-12-24", "slot": "evening"}
    say(store, tms, c, "haan")
    assert fake.bookings("AWB0001") == 1


# ---------------------------------------------------------------- 2. clock times mean a slot
@pytest.mark.parametrize("text,day,slot", [
    ("Kal 5 baje ke baad aana", 1, "evening"),
    ("after 5 tomorrow", 1, "evening"),
    ("कल 4 बजे के बाद आइए", 1, "evening"),
    ("tomorrow 11 am", 1, "morning"),
    ("kal 2 baje", 1, "afternoon"),
    ("நாளை 6 மணிக்கு மேல்", 1, "evening"),
    ("naalai 10 manikku", 1, "morning"),
    ("before 12 tomorrow", 1, "morning"),
    ("parso 3 baje ke baad", 2, "afternoon"),
    ("tomorrow at 6:30 pm", 1, "evening"),
])
def test_clock_times_become_a_slot(text, day, slot):
    found = r(text)
    assert found.get("day") == day and found.get("slot") == slot


@pytest.mark.parametrize("text", ["House 5, near temple, pin 110016", "Flat 302, 3rd floor", "order 5 items"])
def test_numbers_that_are_not_times_give_no_slot(text):
    assert "slot" not in r(text)


# ---------------------------------------------------------------- 3. change one part, keep the other
@pytest.mark.parametrize("first,second,date,slot", [
    ("kal subah", "nahi, shaam ko", "2026-12-24", "evening"),
    ("कल सुबह", "नहीं, शाम को", "2026-12-24", "evening"),
    ("நாளை காலை", "இல்லை, மாலை", "2026-12-24", "evening"),
    ("tomorrow morning", "no, afternoon", "2026-12-24", "afternoon"),
    ("friday evening", "no, saturday", "2026-12-26", "evening"),
    ("parso dopahar", "nahi, kal", "2026-12-24", "afternoon"),
])
def test_changing_one_part_keeps_the_other(store, tms, fake, first, second, date, slot):
    c, _ = begin(store, tms, fake)
    say(store, tms, c, first)
    say(store, tms, c, second)
    assert plan(store, c) == {"action": "reattempt", "date": date, "slot": slot}
    assert conv(store, c)["state"] == "confirm"


# ---------------------------------------------------------------- 4. opt-out in everyday words
@pytest.mark.parametrize("text", [
    "don't message me again",
    "please stop messaging me",
    "no more messages please",
    "mujhe message mat karo",
    "dobara message mat karna",
    "मुझे दोबारा मैसेज मत करना",
    "இனி எனக்கு மெசேஜ் அனுப்ப வேண்டாம்",
    "inime message panna vendam",
])
def test_opt_out_in_everyday_words(text):
    assert r(text).get("stop")


@pytest.mark.parametrize("text", ["Stop wasting my time", "don't call, just deliver tomorrow",
                                  "stop at the gate, come tomorrow"])
def test_not_an_opt_out(text):
    assert not r(text).get("stop")


def test_everyday_opt_out_silences_the_chat(store, tms, fake):
    c, _ = begin(store, tms, fake)
    assert say(store, tms, c, "don't message me again")
    assert fake.ships["AWB0001"]["opted_out"] and say(store, tms, c, "hello?") == []


# ---------------------------------------------------------------- 5. "not tomorrow, after that"
@pytest.mark.parametrize("text,day", [
    ("Not home tomorrow, come after that", 2),
    ("kal ghar pe nahi hoon, uske baad aana", 2),
    ("कल घर पर नहीं हूँ, उसके बाद आइए", 2),
    ("நாளை வீட்டில் இல்லை, அதுக்கு அப்புறம் வாங்க", 2),
    ("naalai veetla illa, adhukku apram vaanga", 2),
    ("can't do tomorrow, day after works", 2),
])
def test_after_a_day_they_cannot_do(text, day):
    assert r(text).get("day") == day


@pytest.mark.parametrize("text", ["not tomorrow", "kal nahi", "कल नहीं", "நாளை வேண்டாம்", "not home tomorrow"])
def test_a_day_they_cannot_do_is_not_the_day(text):
    assert "day" not in r(text)


# ---------------------------------------------------------------- 6. "didn't want it, but send it"
@pytest.mark.parametrize("text,day,slot", [
    ("I didn't want it, but send it tomorrow morning", 1, "morning"),
    ("pehle nahi chahiye tha, par kal subah bhej do", 1, "morning"),
    ("मुझे नहीं चाहिए था, लेकिन कल सुबह भेज दीजिए", 1, "morning"),
    ("முதலில் வேண்டாம் என்றேன், ஆனால் நாளை காலை அனுப்புங்கள்", 1, "morning"),
    ("don't want to return it, deliver tomorrow evening", 1, "evening"),
])
def test_unwilling_then_asks_for_delivery(text, day, slot):
    found = r(text)
    assert not found.get("return") and found.get("day") == day and found.get("slot") == slot


def test_return_with_a_day_named_is_still_a_return():
    assert r("return it, I won't be home tomorrow either").get("return")


# ---------------------------------------------------------------- 7. Tamil spoken, Tanglish, weekdays
@pytest.mark.parametrize("text,day,slot", [
    ("naalaikku saayangalam vaanga", 1, "evening"),
    ("nalaiku kaalaila", 1, "morning"),
    ("naalai maruthinam madhiyam", 2, "afternoon"),
    ("நாளைக்கு சாயங்காலம் வாங்க", 1, "evening"),
    ("நாளன்னைக்கு மதியம்", 2, "afternoon"),
    ("வெள்ளிக்கிழமை காலை", 2, "morning"),
    ("sani kizhamai saayangalam", 3, "evening"),
    ("velli kizhamai kaalai", 2, "morning"),
])
def test_tamil_spoken_tanglish_and_weekdays(text, day, slot):
    found = r(text)
    assert found.get("day") == day and found.get("slot") == slot


@pytest.mark.parametrize("text,key", [("aamaa", "yes"), ("sari", "yes"), ("seri", "yes"), ("illa", "no"),
                                      ("venam", "no")])
def test_tanglish_yes_and_no(text, key):
    assert r(text).get(key)


# ---------------------------------------------------------------- 8. refused parcel: "no" means return
@pytest.mark.parametrize("text", ["no", "nahi", "नहीं", "இல்லை", "illa", "no thanks"])
def test_no_on_a_refused_parcel_means_return(store, tms, fake, text):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    say(store, tms, c, text)
    assert plan(store, c) == {"action": "rto"} and conv(store, c)["state"] == "confirm"
    assert fake.writes_sent() == 0                     # still asks before returning


@pytest.mark.parametrize("text", ["कैंसल कर दो", "cancel kar do", "कैंसल"])
def test_hindi_cancel_is_a_return(text):
    assert r(text).get("return")


def test_yes_on_a_refused_parcel_asks_when(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    reply = say(store, tms, c, "haan")
    assert fake.writes_sent() == 0 and conv(store, c)["state"] != "confirm"
    assert "subah" in reply[0].lower() or "morning" in reply[0].lower()


# ---------------------------------------------------------------- 9. address in pieces
def _address_chat(store, tms, fake, pieces):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    for p in pieces:
        say(store, tms, c, p)
    return c


@pytest.mark.parametrize("pieces,line1,landmark,pincode", [
    (["pincode 560038", "Flat 4B, Sunrise Apartments", "near metro station"],
     "Flat 4B, Sunrise Apartments", "metro station", "560038"),
    (["near SBI ATM", "House 12, MG Road", "pin ५६००३८"], "House 12, MG Road", "SBI ATM", "560038"),
    (["mera address hai Flat 7, Green Park", "landmark Shiv Mandir", "110016"],
     "Flat 7, Green Park", "Shiv Mandir", "110016"),
    (["no, Flat 9, Lake View", "near water tank", "400 012"], "Flat 9, Lake View", "water tank", "400012"),
    (["मेरा पता है House 3, Sector 5", "पानी टंकी के पास", "पिनकोड ४०००१२"], "House 3, Sector 5", "पानी टंकी", "400012"),
    (["Door 11, Anna Street", "கோயில் அருகில்", "பின்கோடு 560 038"], "Door 11, Anna Street", "கோயில்", "560038"),
])
def test_address_in_pieces_in_any_order(store, tms, fake, pieces, line1, landmark, pincode):
    c = _address_chat(store, tms, fake, pieces)
    p = plan(store, c)
    assert (p.get("line1"), p.get("landmark"), p.get("pincode")) == (line1, landmark, pincode)
    assert conv(store, c)["state"] == "confirm"
    say(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["address"]["line1"] == line1


@pytest.mark.parametrize("text", ["mera address hai Flat 7, Green Park, pin 110016",
                                  "my address is Flat 7, Green Park, pin 110016",
                                  "no, Flat 7, Green Park, pin 110016",
                                  "मेरा पता है Flat 7, Green Park, पिन 110016"])
def test_lead_in_words_are_not_part_of_the_address(text):
    assert r(text)["address"]["line1"] == "Flat 7, Green Park"


# ---------------------------------------------------------------- 10. lockout counts each visitor behind Caddy
def test_one_visitors_wrong_passwords_do_not_lock_out_others(monkeypatch):
    import json as _json
    import urllib.error
    import urllib.request

    from app import auth, config
    from app.db import Store
    from app.main import create_app
    from tests.test_eval_api import Server

    monkeypatch.setattr(config, "ADMIN_PASSWORD", "right-password")
    auth._failures.clear()
    server = Server(create_app(store=Store(":memory:"), run_jobs=False), behind_proxy=True)

    def login(password, visitor):
        req = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/console/login", method="POST",
                                     data=_json.dumps({"password": password}).encode(),
                                     headers={"Content-Type": "application/json", "X-Forwarded-For": visitor})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            return e.code

    try:
        assert [login("guess", "203.0.113.7") for _ in range(5)] == [401] * 5
        assert login("right-password", "203.0.113.7") == 429        # that visitor is locked out
        assert login("right-password", "198.51.100.20") == 200      # a judge somewhere else is not
    finally:
        server.stop()
