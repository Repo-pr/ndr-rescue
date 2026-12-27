"""Opt-out by one simple rule, condolences, and addresses saved wrong."""
import pytest

from app import understand
from tests.conftest import FIXED_NOW
from tests.test_agent import begin, conv, say as send


def read(text):
    return understand.read(text, FIXED_NOW)


def _opted(fake):
    return bool(fake.ships["AWB0001"].get("opted_out"))


# ---- a STOP sentence at the start is an opt-out, whatever follows
@pytest.mark.parametrize("text", ["STOP - wrong person", "Stop. I will call you if I need", "Stop this",
                                  "STOP, please stop, I blocked you twice today", "Stop!", "Stop: not interested"])
def test_a_message_that_starts_with_stop_is_an_opt_out(text):
    assert read(text).get("stop"), text


# ---- more ways to say it
@pytest.mark.parametrize("text", ["quit messaging me", "stop spamming me", "spam mat karo", "message mat bheja karo",
                                  "message bhejna chhodo", "enakku message venaam", "take my number off",
                                  "I don't want your messages", "mujhe aapke message nahi chahiye", "உங்க மெசேஜ் வேண்டாம்"])
def test_more_opt_outs(text):
    assert read(text).get("stop"), text


# ---- never an opt-out
@pytest.mark.parametrize("text", ["please don't stop messaging me updates", "raat ko message mat karo",
                                  "don't message at night, mornings are fine", "stop at the gate and call me"])
def test_wants_messages_is_not_an_opt_out(text):
    assert not read(text).get("stop"), text


# ---- a doubtful one is asked about, never read as a return or a day
@pytest.mark.parametrize("text", ["don't send him a message, he is not at home", "no messages tomorrow please, I'm in a meeting",
                                  "messages se pareshan hoon"])
def test_a_doubtful_message_stop_is_asked_never_a_return(store, tms, fake, text):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    reply = send(store, tms, c, text)
    assert not _opted(fake) and fake.writes_sent() == 0
    assert (conv(store, c)["plan"] or {}).get("action") != "rto", text
    assert reply and "STOP" in reply[0], reply


@pytest.mark.parametrize("text", ["I don't want your messages", "mujhe aapke message nahi chahiye"])
def test_dont_want_your_messages_is_never_a_return(text):
    assert not read(text).get("return"), text


# ---- condolences
@pytest.mark.parametrize("text", ["मेरे पापा नहीं रहे, यह उन्होंने मँगाया था", "papa ki death ho gayi", "she is no more",
                                  "my father passed away yesterday", "mere papa nahi rahe"])
def test_condolence(text):
    assert read(text).get("handoff") == "bereavement", text


@pytest.mark.parametrize("text", ["हम कल घर पर नहीं रहेंगे", "papa ghar pe nahi rahe toh bhai le lega", "my phone died"])
def test_no_condolence(text):
    assert read(text).get("handoff") != "bereavement", text


# ---- addresses
def _to_address_readback(store, tms, fake, line="Flat 7, Rose Apts, near Metro Mall, 560038"):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE")
    send(store, tms, c, line)
    assert conv(store, c)["state"] == "confirm"
    return c


def test_yes_but_a_new_house_number_is_a_correction(store, tms, fake):
    # Round 7: a short correction asks for the full line, then that line is read back.
    c = _to_address_readback(store, tms, fake)
    reply = send(store, tms, c, "yes but it is Flat 9")
    assert fake.writes_sent() == 0 and any("full address line" in r for r in reply), reply
    reply = send(store, tms, c, "Flat 9, Rose Apts")
    assert "Flat 9, Rose Apts" in reply[-1], reply
    send(store, tms, c, "yes")
    assert fake.ships["AWB0001"]["address"]["line1"] == "Flat 9, Rose Apts"


@pytest.mark.parametrize("text", ["landmark is wrong, it is near City Hospital", "the landmark is near City Hospital"])
def test_a_new_landmark_keeps_the_house(store, tms, fake, text):
    c = _to_address_readback(store, tms, fake)
    send(store, tms, c, text)
    p = conv(store, c)["plan"]
    assert p["line1"] == "Flat 7, Rose Apts" and p["landmark"] == "City Hospital", p


def test_a_phone_number_is_never_saved_in_the_address():
    a = understand.read_address("Flat 7, Lake Road, near temple, 560038, my number 98123" + "45670")
    assert a and "98123" not in (a["line1"] or "") and "number" not in (a["line1"] or "").lower(), a


def test_a_new_city_pincode_does_not_keep_the_old_city(store, tms, fake):
    c = _to_address_readback(store, tms, fake, "Flat 7, Rose Apts, near Metro Mall, 560038")   # parcel is in Delhi
    p = conv(store, c)["plan"]
    assert p["city"] != "Delhi", p


def test_a_city_the_customer_types_is_used(store, tms, fake):
    c = _to_address_readback(store, tms, fake, "Flat 7, Rose Apts, near Metro Mall, Bengaluru 560038")
    assert conv(store, c)["plan"]["city"] == "Bengaluru"


def test_same_city_pincode_keeps_the_city(store, tms, fake):
    c = _to_address_readback(store, tms, fake, "Flat 7, Rose Apts, near Metro Mall, 110016")
    assert conv(store, c)["plan"]["city"] == "Delhi"


# Round 67, BA2: "बंद करो ... मैसेज" opts out only when the messages are what is being stopped.
import pytest as _pytest  # noqa: E402
from app import dates as _dates, understand as _u  # noqa: E402


@_pytest.mark.parametrize("text", ["कॉल करना बंद करो मैसेज भेजो", "दुकान बंद करो मैसेज करूँगा", "फ़ोन बंद करो मैसेज करो",
                                   "कॉल मत करो मैसेज करो"])
def test_stopping_something_else_is_not_an_opt_out(text):
    assert not _u.read(text, _dates.now_ist()).get("stop"), text


@_pytest.mark.parametrize("text", ["बंद करो ये मैसेज", "बंद करो मैसेज", "भाई बंद करो मैसेज", "मैसेज भेजना बंद करो",
                                   "मैसेज मत भेजो", "बंद करो", "STOP"])
def test_stopping_the_messages_still_opts_out_at_once(text):
    assert _u.read(text, _dates.now_ist()).get("stop"), text
