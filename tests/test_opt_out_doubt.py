"""An opt-out can't be taken back by the customer in chat, so only a clear one acts at once.

"Don't send" about the PARCEL ("वापस मत भेजो" = don't return it, "कल मत भेजो" = not
tomorrow) is not an opt-out. A bare "don't send" with nothing else still is one (review round 2).
FRESH_* lists were written before the new rule and not used to shape it."""
import pytest

from app import understand
from tests.conftest import FIXED_NOW
from tests.test_agent import begin, conv, say as send


def _opted(fake):
    return bool(fake.ships["AWB0001"].get("opted_out"))


# ---- about the parcel: never an opt-out
PARCEL_NOT_STOP = [
    ("hi", "वापस मत भेजो"), ("hi", "कल मत भेजो, परसों भेजो"), ("ta", "திருப்பி அனுப்பாதீங்க"),
    ("en", "don't send it back"), ("hinglish", "wapas mat bhejo"),
]
FRESH_PARCEL_NOT_STOP = [
    ("en", "don't send it tomorrow, send it on saturday"), ("en", "please don't return the parcel"),
    ("hinglish", "kal mat bhejo, parso bhejna"), ("hinglish", "parcel wapas mat bhejna, mujhe chahiye"),
    ("hi", "आज मत भेजो, शनिवार को भेजो"), ("hi", "पार्सल वापस मत करो"),
    ("ta", "நாளை அனுப்பாதீங்க, சனிக்கிழமை அனுப்புங்க"), ("ta", "பார்சலை திருப்பி அனுப்ப வேண்டாம்"),
]


@pytest.mark.parametrize("lang,text", PARCEL_NOT_STOP + FRESH_PARCEL_NOT_STOP)
def test_dont_send_about_the_parcel_is_not_an_opt_out(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, text)
    assert not _opted(fake), text
    assert conv(store, c)["state"] != "opted_out"


@pytest.mark.parametrize("text", ["don't send it back", "wapas mat bhejo", "वापस मत भेजो", "திருப்பி அனுப்பாதீங்க",
                                  "please don't return the parcel", "पार्सल वापस मत करो"])
def test_dont_send_it_back_is_never_a_return(text):
    found = understand.read(text, FIXED_NOW)
    assert not found.get("return") and not found.get("stop"), (text, found)


@pytest.mark.parametrize("text", ["कल मत भेजो, परसों भेजो", "kal mat bhejo, parso bhejna"])
def test_not_tomorrow_day_after_picks_the_day_after(text):
    found = understand.read(text, FIXED_NOW)
    assert found.get("day") == 2, (text, found)          # the day after tomorrow


# ---- clear opt-outs: act at once, no question
CLEAR_STOP = [
    ("en", "STOP"), ("hi", "मैसेज मत भेजो"), ("hinglish", "stop bhejna band karo"), ("hinglish", "contact mat karo"),
    ("en", "don't contact me"), ("ta", "என்னை தொடர்பு கொள்ள வேண்டாம்"), ("ta", "thodarbu kolla vendam"),
]
FRESH_CLEAR_STOP = [
    ("en", "please stop messaging me"), ("en", "stop sending me messages"), ("hinglish", "mujhe message mat bhejo"),
    ("hinglish", "mujhe contact mat karna"), ("hi", "अब मुझे संपर्क मत करो"), ("hi", "मुझे और मैसेज नहीं चाहिए"),
    ("ta", "எனக்கு மெசேஜ் அனுப்பாதீங்க"), ("ta", "enakku message anuppadheenga"),
]


@pytest.mark.parametrize("lang,text", CLEAR_STOP + FRESH_CLEAR_STOP)
def test_a_clear_opt_out_acts_at_once(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, text)
    assert _opted(fake), text
    assert conv(store, c)["state"] == "opted_out"


# ---- a bare "don't send" is still an opt-out, at once
BARE = [("hi", "मत भेजो"), ("ta", "அனுப்பாதீங்க"), ("ta", "anuppadheenga"), ("hinglish", "mat bhejo"),
        ("en", "don't send")]


@pytest.mark.parametrize("lang,text", BARE)
def test_a_bare_dont_send_is_still_an_opt_out(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, text)
    assert _opted(fake), text


# ---- two yeses the yes fix asked again
@pytest.mark.parametrize("lang,text", [("en", "ok no issue"), ("hinglish", "haan koi dikkat nahi")])
def test_no_issue_is_a_clear_yes(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, {"en": "tomorrow evening", "hinglish": "kal shaam"}[lang])
    send(store, tms, c, text)
    assert fake.bookings("AWB0001") == 1, text


# ---- from the research list (26 Dec): checked after 15897fc, these were still wrong
@pytest.mark.parametrize("text", ["thiruppi anuppadheenga", "நாளை அனுப்ப வேண்டாம்", "stop sending the wrong boy"])
def test_research_list_not_an_opt_out(text):
    found = understand.read(text, FIXED_NOW)
    assert not found.get("stop"), (text, found)


@pytest.mark.parametrize("text", ["நாளை அனுப்ப வேண்டாம்", "I never said return it", "I didn't say cancel"])
def test_research_list_not_a_return(text):
    found = understand.read(text, FIXED_NOW)
    assert not found.get("return"), (text, found)


@pytest.mark.parametrize("text,slot", [("सुबह मत भेजो, शाम को भेजो", "evening"), ("subah mat bhejo, shaam ko bhejo", "evening"),
                                       ("don't send in the morning, send in the evening", "evening")])
def test_a_slot_said_with_dont_send_is_refused(text, slot):
    assert understand.read(text, FIXED_NOW).get("slot") == slot, text


# ---- about the courier, not about messages (26 Dec, after cd6d155)
COURIER_NOT_STOP = [
    ("en", "don't send the same delivery boy"), ("en", "please don't send that rider again"), ("en", "do not send the same driver"),
    ("hinglish", "same delivery wala mat bhejo"), ("hinglish", "wo ladka mat bhejna"),
    ("hi", "वही लड़का मत भेजो"), ("hi", "उस डिलीवरी वाले को मत भेजना"),
    ("ta", "அதே டெலிவரி பையனை அனுப்பாதீங்க"), ("ta", "same delivery boy anuppadheenga"),
]


@pytest.mark.parametrize("lang,text", COURIER_NOT_STOP)
def test_dont_send_the_courier_is_not_an_opt_out(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, text)
    assert not _opted(fake), text
