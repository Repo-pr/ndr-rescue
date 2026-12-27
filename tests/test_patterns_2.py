"""Re-review (83/86 seen, 50/60 unseen): the 8 patterns still missed, with
new chats in English, Hinglish, Hindi script and Tamil (script and Roman).

'Now' is Wed 23 Dec 2026, 10 AM IST: +1 = Thu 24, +2 = Fri 25, +3 = Sat 26.
"""
import pytest

from app.understand import read
from app.dates import IST
from datetime import datetime
from tests.test_agent import begin, conv, say

NOW = datetime(2026, 12, 23, 10, tzinfo=IST)


def r(text):
    return read(text, NOW)


def plan(store, c):
    return conv(store, c)["plan"] or {}


# ---------------------------------------------------------------- 1. opt-out, many wordings (legal rule)
OPT_OUTS = [
    # English
    "remove my number", "Please remove my number from your list", "delete my number",
    "stop messaging me", "stop sending me messages", "do not contact me again",
    "unsubscribe me", "I don't want any more messages", "leave me alone, no more texts",
    "take me off your list",
    # Hinglish
    "mera number hata do", "number delete karo", "message karna band karo",
    "mujhe message mat bhejo", "ab message mat karna", "messages band karo yaar",
    # Hindi script
    "मैसेज करना बंद करो", "मुझे मैसेज मत करो", "मेरा नंबर हटा दो", "अब मैसेज मत भेजना",
    "संदेश भेजना बंद करें", "मेसेज बंद करो",
    # Tamil script and Roman Tamil
    "அனுப்பாதீங்க", "மெசேஜ் அனுப்பாதீங்க", "மெசேஜ் பண்ணாதீங்க", "என் நம்பரை நீக்குங்கள்",
    "இனி மெசேஜ் வேண்டாம்", "message anuppadheenga", "ini message venam", "en number-a remove pannunga",
]


@pytest.mark.parametrize("text", OPT_OUTS)
def test_opt_out_in_many_wordings(text):
    assert r(text).get("stop")


@pytest.mark.parametrize("text", ["please remove the old address, new one is Flat 4, pin 560038",
                                  "stop by after 5 tomorrow", "don't send it today, send tomorrow",
                                  "number 4 building, near park", "मैसेज मिला, कल आइए"])
def test_these_are_not_opt_outs(text):
    assert not r(text).get("stop")


@pytest.mark.parametrize("text", ["remove my number", "मैसेज करना बंद करो", "அனுப்பாதீங்க", "message karna band karo"])
def test_opt_out_silences_the_chat_and_writes_nothing(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    say(store, tms, c, "kal shaam")                       # even with a plan waiting for yes
    assert say(store, tms, c, text)                       # one confirmation
    assert conv(store, c)["state"] == "opted_out" and fake.ships["AWB0001"]["opted_out"]
    assert say(store, tms, c, "yes") == [] and fake.bookings("AWB0001") == 0   # the only write is the opt-out


# ---------------------------------------------------------------- 2. more ways to say yes
YESES = ["yess", "yesss", "yes thanks", "yes thank you", "ok thanks", "yes pls", "yea",
         "haan ji thanks", "ha theek hai", "हाँ धन्यवाद", "जी हाँ", "ஆமா", "ஆமா சரி", "aama", "aama da", "seri thanks"]


@pytest.mark.parametrize("text", YESES)
def test_more_ways_to_say_yes(text):
    found = r(text)
    assert found.get("yes") and not found.get("no")


@pytest.mark.parametrize("text", YESES)
def test_these_yeses_book_the_plan(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    say(store, tms, c, "kal shaam")
    say(store, tms, c, text)
    assert fake.bookings("AWB0001") == 1


# ---------------------------------------------------------------- 3. a plain landmark when we asked for one
@pytest.mark.parametrize("answer", ["City Stadium", "शिव मंदिर", "Hanuman mandir", "பஸ் ஸ்டாண்ட்", "SBI ATM",
                                    "Big Bazaar opposite"])
def test_plain_landmark_when_only_the_landmark_is_missing(store, tms, fake, answer):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    say(store, tms, c, "Flat 12, Rose Apartments, pincode 560038")
    assert plan(store, c).get("landmark") is None           # we asked for the landmark
    say(store, tms, c, answer)
    p = plan(store, c)
    assert p.get("landmark") and p["landmark"].split()[0].lower() in answer.lower()
    assert p["line1"] == "Flat 12, Rose Apartments" and conv(store, c)["state"] == "confirm"


@pytest.mark.parametrize("answer", ["yes", "kal aana", "?", "what is a landmark?", "no"])
def test_a_reply_that_is_not_a_place_is_not_saved_as_landmark(store, tms, fake, answer):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    say(store, tms, c, "Flat 12, Rose Apartments, pincode 560038")
    say(store, tms, c, answer)
    assert not plan(store, c).get("landmark")


# ---------------------------------------------------------------- 4. "nahi, shaam ko" keeps the day
@pytest.mark.parametrize("first,second,date", [
    ("kal subah", "nahi, shaam ko", "2026-12-24"),
    ("kal subah", "Nahi shaam ko", "2026-12-24"),
    ("kal 11 baje", "nahi, shaam ko", "2026-12-24"),
    ("tomorrow morning", "nahi, shaam ko aana", "2026-12-24"),
    ("parso dopahar", "nahi nahi, shaam ko", "2026-12-25"),
    ("friday morning", "no, evening", "2026-12-25"),
    ("naalai kaalai", "illa, maalai", "2026-12-24"),
    ("कल 10 बजे", "नहीं, शाम को", "2026-12-24"),
])
def test_no_evening_keeps_the_day_and_changes_the_slot(store, tms, fake, first, second, date):
    c, _ = begin(store, tms, fake)
    say(store, tms, c, first)
    assert conv(store, c)["state"] == "confirm"
    say(store, tms, c, second)
    assert plan(store, c) == {"action": "reattempt", "date": date, "slot": "evening"}
    assert conv(store, c)["state"] == "confirm"
    say(store, tms, c, "haan")
    assert fake.bookings("AWB0001") == 1


# ---------------------------------------------------------------- 5. a date with no month
@pytest.mark.parametrize("text,day,slot", [
    ("On 25th evening", 2, "evening"),
    ("25th evening", 2, "evening"),
    ("on the 26th morning", 3, "morning"),
    ("25 tarikh ko shaam", 2, "evening"),
    ("25 तारीख शाम को", 2, "evening"),
    ("25ஆம் தேதி மாலை", 2, "evening"),
    ("on 24 afternoon", 1, "afternoon"),
])
def test_a_date_without_a_month(text, day, slot):
    found = r(text)
    assert found.get("day") == day and found.get("slot") == slot


def test_a_day_number_already_gone_this_month_means_next_month():
    assert r("on 5th morning").get("day") == (datetime(2027, 1, 5).date() - NOW.date()).days


@pytest.mark.parametrize("text", ["Flat 25, near park", "order 25 items", "25 rupees change"])
def test_plain_numbers_are_not_dates(text):
    assert "day" not in r(text)


# ---------------------------------------------------------------- 6. landmark and pincode with no comma
@pytest.mark.parametrize("text,landmark,pincode", [
    ("near post office pincode is 560041", "post office", "560041"),
    ("near SBI ATM pin 560038", "SBI ATM", "560038"),
    ("landmark city mall pincode 400012", "city mall", "400012"),
    ("शिव मंदिर के पास पिन 110016", "शिव मंदिर", "110016"),
    ("post office ke paas pincode 560041", "post office", "560041"),
    ("பஸ் ஸ்டாண்ட் அருகில் பின்கோடு 641012", "பஸ் ஸ்டாண்ட்", "641012"),
])
def test_landmark_and_pincode_without_a_comma(text, landmark, pincode):
    a = r(text)["address"]
    assert (a["landmark"], a["pincode"]) == (landmark, pincode)


def test_whole_address_with_no_commas():
    a = r("Flat 7 Rose Apartments near park pincode 560041")["address"]
    assert (a["line1"], a["landmark"], a["pincode"]) == ("Flat 7 Rose Apartments", "park", "560041")


# ---------------------------------------------------------------- 7. "take it back" on a refused parcel
@pytest.mark.parametrize("text", ["Take it back", "please take it back", "take back the parcel",
                                  "wapas le jao", "isko wapas le jaao", "वापस ले जाओ", "திருப்பி எடுத்துட்டு போங்க",
                                  "thirumbi eduthuttu ponga", "return kar do", "isko return kar dijiye",
                                  "wapas bhej do", "रिटर्न कर दो", "return pannunga"])
def test_take_it_back_is_a_return(store, tms, fake, text):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    say(store, tms, c, text)
    assert plan(store, c) == {"action": "rto"} and conv(store, c)["state"] == "confirm"
    assert fake.writes_sent() == 0                       # still asks for yes first


# ---------------------------------------------------------------- 8. pay words in other scripts; Roman "maalai"
@pytest.mark.parametrize("text", ["கூகுள் பே", "கூகுள் பேல பண்றேன்", "ஜிபே", "போன்பே", "யுபிஐ",
                                  "गूगल पे से दूंगा", "फोनपे", "पेटीएम", "gpay pannuren", "google pay la"])
def test_pay_words_in_any_script(text):
    assert r(text).get("prepaid")


def test_google_pay_in_tamil_starts_the_pay_online_plan(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="COD_NOT_READY")
    say(store, tms, c, "கூகுள் பே")
    assert plan(store, c) == {"action": "prepaid"}


@pytest.mark.parametrize("text,day", [("naalai maalai", 1), ("maalai varunga", None), ("maalaila vaanga", None),
                                     ("naalai maalaiyil", 1)])
def test_roman_tamil_maalai_is_evening(text, day):
    found = r(text)
    assert found.get("slot") == "evening" and found.get("day") == day


def test_return_kar_do_then_haan_confirms_one_return(store, tms, fake):
    """Found by the 30-chats-at-once test: "return kar do" was read as a plain yes."""
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    say(store, tms, c, "return kar do")
    assert plan(store, c) == {"action": "rto"}
    say(store, tms, c, "haan")
    assert fake.ships["AWB0001"]["status"] == "RTO_CONFIRMED"
