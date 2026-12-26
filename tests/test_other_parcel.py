"""Round 41 EE1: a request about another parcel is never carried out on this one (a return is final)."""
import pytest
from tests.test_round13_14 import begin, send

OTHER = [("en", "this is my brother's number, his parcel is AWB0007, cancel his"), ("en", "reschedule AWB0009 for friday morning"),
         ("en", "return my second order not this one"), ("en", "the shoes one is mine, the other order send back"),
         ("hinglish", "bhai ka parcel hai AWB0004, usko cancel kar do"), ("hinglish", "mera doosra order wapas karo, yeh nahi"),
         ("hinglish", "AWB0005 ka address badalna hai, naya 12 MG Road near metro 560038"),
         ("hi", "दूसरा पार्सल वापस कर दो, यह वाला रखूँगा"), ("ta", "இன்னொரு பார்சலை திருப்பி அனுப்புங்க, இது வேணும்")]
YES = {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}


@pytest.mark.parametrize("lang, text", OTHER)
def test_another_parcels_request_writes_nothing_here(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    reply = send(store, tms, c, text)
    send(store, tms, c, YES[lang])
    assert fake.bookings("AWB0001") == 0 and len(fake.ships["AWB0001"]["timeline"]) == 1, (text, reply)


def test_four_after_it_reaches_a_person(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "reschedule AWB0009 for friday morning")
    send(store, tms, c, "4")
    assert store.rows("SELECT state FROM conversations WHERE id=?", (c,))[0]["state"] == "human"


@pytest.mark.parametrize("text", ["AWB0001 tomorrow evening", "dusra din aana, kal shaam", "another day please, tomorrow evening",
                                  "Flat 7, Lake Road, 560038, tomorrow evening"])
def test_this_parcel_and_another_day_still_work(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, text)
    assert "only about your" not in " ".join(map(str, reply)), (text, reply)


def test_both_parcels_plans_this_one_and_says_so(store, tms, fake):
    c, _ = begin(store, tms, fake)
    reply = send(store, tms, c, "both parcels tomorrow evening")
    assert "only this" in str(reply[0]), reply
    send(store, tms, c, "yes")
    assert fake.bookings("AWB0001") == 1


def test_the_return_read_back_names_the_parcel(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    reply = send(store, tms, c, "return it")
    assert "AWB0001" in " ".join(map(str, reply)), reply
