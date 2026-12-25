"""A reply that is not a clear yes must never book (rival review, 26 Dec).

While a plan waits for the customer's YES, these replies booked the parcel
before this fix. Each now gets the question asked once more, and nothing is
written. Genuine yes replies in all four languages still book."""
import pytest

from app.templates import say
from tests.test_agent import begin, conv, say as send

NOT_A_YES = [
    ("en", "I didn't say yes"), ("en", "I never said yes to this"), ("en", "I will confirm later"),
    ("en", "wait, don't confirm yet"), ("en", "yes I will tell you tomorrow"), ("en", "ok let me think"),
    ("en", "maybe yes"), ("en", "yes?"), ("en", "not sure, yes maybe"), ("en", "yes but let me check first"),
    ("hinglish", "haan sochta hoon"), ("hinglish", "haan? kaunsa parcel"), ("hinglish", "haan baad mein batata hoon"),
    ("hinglish", "shayad haan"), ("hinglish", "haan lekin ruko"),
    ("hi", "मैंने हाँ नहीं कहा"), ("hi", "हाँ लेकिन पहले बताओ कितना पैसा"), ("hi", "शायद हाँ"), ("hi", "हाँ, सोचकर बताता हूँ"),
    ("ta", "ஆம் ஆனால் நாளை இல்லை"), ("ta", "ஆம், யோசித்து சொல்கிறேன்"), ("ta", "ஒருவேளை ஆம்"), ("ta", "சரி, பிறகு சொல்கிறேன்"),
]


@pytest.mark.parametrize("lang,text", NOT_A_YES)
def test_a_reply_that_is_not_a_clear_yes_never_books(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, {"en": "tomorrow evening", "hinglish": "kal shaam", "hi": "कल शाम", "ta": "நாளை மாலை"}[lang])
    assert conv(store, c)["state"] == "confirm"
    send(store, tms, c, text)
    assert fake.bookings("AWB0001") == 0 and fake.writes_sent() == 0, text
    assert conv(store, c)["state"] in ("confirm", "human"), text


def test_after_asking_again_a_clear_yes_books_once(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow evening")
    replies = send(store, tms, c, "maybe yes")
    assert replies[-1] == say("back_yes", "en")
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1


GENUINE = [("en", t) for t in ("yes", "Yes please", "yess", "yes thanks", "ok", "okay, go ahead", "correct", "confirm",
                               "yes 👍", "sure", "that's right")] + \
          [("hinglish", t) for t in ("haan", "haan ji", "ha theek hai", "haan sahi hai", "bilkul", "haan kar do")] + \
          [("hi", t) for t in ("हाँ", "हाँ जी", "हाँ सही है", "ठीक है", "बिल्कुल")] + \
          [("ta", t) for t in ("ஆம்", "ஆமா", "சரி", "ஆமாம் சரி", "aama")]


@pytest.mark.parametrize("lang,text", GENUINE)
def test_a_genuine_yes_still_books_in_every_language(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, {"en": "tomorrow evening", "hinglish": "kal shaam", "hi": "कल शाम", "ta": "நாளை மாலை"}[lang])
    send(store, tms, c, text)
    assert fake.bookings("AWB0001") == 1, text


def test_an_unsure_yes_to_a_return_does_not_return_the_parcel(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED", lang="hinglish")
    send(store, tms, c, "return kar do")
    assert conv(store, c)["state"] == "confirm"
    send(store, tms, c, "haan return kar do? sochta hoon")
    assert fake.ships["AWB0001"]["status"] != "RTO_CONFIRMED"
