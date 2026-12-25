"""Round 2 of the wrong-yes fix: while a plan waits for YES, only a clear yes books.

FRESH_* phrases were written before the new rule, and not used to design it,
so their first-try result is an honest measure (reported in the commit).
REPORTED_* are the replies the coordinator found still booking after 9f1a95a."""
import pytest

from tests.test_agent import begin, conv, say as send

FIRST = {"en": "tomorrow evening", "hinglish": "kal shaam", "hi": "कल शाम", "ta": "நாளை மாலை"}

REPORTED_NOT_YES = [
    ("en", "who said yes"), ("en", "ok give me some time"), ("en", "yes if my husband agrees"),
    ("en", "I can't confirm right now"), ("en", "please confirm the price first"), ("en", "ok call you back"),
    ("hinglish", "ek minute, haan bolta hoon"), ("hinglish", "haan dekhte hain"), ("hinglish", "confirm karne se pehle batao"),
    ("hi", "हाँ देखता हूँ"), ("hi", "अभी हाँ मत समझो"),
]
FRESH_NOT_YES = [
    ("en", "yes, assuming the price is right"), ("en", "ok wait a sec"), ("en", "yes if possible"),
    ("en", "let me ask my wife, ok"), ("en", "ok, I need to check my schedule"), ("en", "sure, after I talk to my brother"),
    ("en", "ok if the guy comes before noon"), ("en", "confirm after I reach home"),
    ("hinglish", "kal batata hoon haan"), ("hinglish", "haan bhai dekhenge"), ("hinglish", "theek hai par abhi nahi"),
    ("hinglish", "haan, mummy se pooch ke"),
    ("hi", "हाँ, पहले घरवालों से पूछ लूँ"), ("hi", "ठीक है, बाद में कन्फर्म करूँगा"), ("hi", "हाँ, अगर पैसे कम हों तो"),
    ("ta", "சரி, ஆனால் விலை சொல்லுங்கள்"), ("ta", "ஆம், அம்மாவிடம் கேட்டு"), ("ta", "சரி, நான் பார்க்கிறேன்"),
]
FRESH_GENUINE = [
    ("en", "yes yes"), ("en", "ok sure"), ("en", "Yes, that's correct"), ("en", "yup, go ahead"), ("en", "ok 👍"),
    ("en", "Yes!"), ("en", "done"), ("en", "perfect thanks"),
    ("hinglish", "Haan haan"), ("hinglish", "ji haan"), ("hinglish", "theek hai bhai"), ("hinglish", "haan bilkul sahi"),
    ("hi", "हाँ जी, ठीक है"), ("hi", "जी हाँ"), ("hi", "हाँ, कर दीजिए"),
    ("ta", "சரி சரி"), ("ta", "ஆமாம், சரிதான்"), ("ta", "sari"),
]


def _confirming(store, tms, fake, lang):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, FIRST[lang])
    assert conv(store, c)["state"] == "confirm"
    return c


@pytest.mark.parametrize("lang,text", REPORTED_NOT_YES + FRESH_NOT_YES)
def test_not_a_clear_yes_never_books(store, tms, fake, lang, text):
    c = _confirming(store, tms, fake, lang)
    send(store, tms, c, text)
    assert fake.writes_sent() == 0, text


@pytest.mark.parametrize("lang,text", FRESH_GENUINE)
def test_a_clear_yes_books(store, tms, fake, lang, text):
    c = _confirming(store, tms, fake, lang)
    send(store, tms, c, text)
    assert fake.bookings("AWB0001") == 1, text


def test_repeating_the_plan_with_a_yes_still_books(store, tms, fake):
    c = _confirming(store, tms, fake, "en")
    send(store, tms, c, "yes, tomorrow evening")
    assert fake.bookings("AWB0001") == 1


@pytest.mark.parametrize("text", ["👍", "✅", "👍👍"])
def test_a_thumbs_up_alone_books(store, tms, fake, text):
    c = _confirming(store, tms, fake, "hinglish")
    send(store, tms, c, text)
    assert fake.bookings("AWB0001") == 1
