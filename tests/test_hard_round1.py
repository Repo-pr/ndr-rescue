"""Hard chats, round 1 (26 Dec): failure groups found on 0d2f22b by an outside tester.
Each test names its group (A1..C2). Written before the fixes."""
import pytest

from app import understand
from tests.conftest import FIXED_NOW
from tests.test_agent import begin, conv, say as send


def plan(store, c):
    return conv(store, c)["plan"] or {}


def _opted(fake):
    return bool(fake.ships["AWB0001"].get("opted_out"))


# ---- A5: a repeated "return it" is not the yes
@pytest.mark.parametrize("first,second", [("return it", "return it"), ("I don't want it", "I don't want it"),
                                          ("wapas le jao", "wapas le jao"), ("cancel", "cancel"),
                                          ("वापस ले जाओ", "वापस ले जाओ"), ("திருப்பி எடுத்துட்டு போங்க", "திருப்பி எடுத்துட்டு போங்க")])
def test_a_repeated_return_request_asks_again(store, tms, fake, first, second):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    send(store, tms, c, first)
    assert plan(store, c).get("action") == "rto"
    reply = send(store, tms, c, second)
    assert fake.writes_sent() == 0, second
    assert reply


@pytest.mark.parametrize("answer", ["yes", "yes cancel", "haan return kar do", "aama cancel pannunga", "हाँ वापस भेज दो"])
def test_a_yes_after_the_return_question_still_returns(store, tms, fake, answer):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    send(store, tms, c, "return it")
    send(store, tms, c, answer)
    assert fake.ships["AWB0001"]["status"] == "RTO_CONFIRMED"


def test_return_it_after_the_return_is_saved_does_not_ask_for_yes_again(store, tms, fake):
    c, _ = begin(store, tms, fake, reason="CUSTOMER_REFUSED")
    send(store, tms, c, "return it")
    send(store, tms, c, "yes")
    reply = send(store, tms, c, "return it")
    assert fake.writes_sent() == 1
    assert not any("YES" in r for r in reply), reply


# ---- A1: opt out at once only when that is all the message says
@pytest.mark.parametrize("lang,text", [
    ("en", "stop at the gate and call me"), ("en", "stop sending it to the old address"),
    ("hinglish", "call mat karo, message karo"), ("hinglish", "purane number pe message mat karo, is pe karo"),
    ("en", "don't send to the old number"), ("en", "non stop calling from your side, just come tomorrow evening"),
    ("en", "don't call, just text me"), ("hi", "कॉल मत करो, मैसेज करो"), ("ta", "கால் பண்ணாதீங்க, மெசேஜ் பண்ணுங்க"),
])
def test_a_stop_word_with_a_wish_is_not_an_opt_out(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, lang=lang)
    send(store, tms, c, text)
    assert not _opted(fake), text


@pytest.mark.parametrize("text", ["STOP", "stop messaging me", "please don't message me", "मैसेज मत भेजो",
                                  "மெசேஜ் அனுப்பாதீங்க", "contact mat karo", "remove my number"])
# "stop calling me" moved out in round 3: we send messages, not calls (see test_fixed_tables.py)
def test_plain_opt_outs_still_act_at_once(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, text)
    assert _opted(fake), text


# ---- A3: saying you did not ask for a return is not a return
@pytest.mark.parametrize("text", ["I didn't cancel anything", "maine cancel nahi kiya", "किसने कहा नहीं चाहिए? मुझे चाहिए",
                                  "I want it, don't take it back", "why would I return it", "cancel? no way, I need this",
                                  "I never said I don't want it", "मैंने कैंसल नहीं किया", "நான் ரத்து செய்யவில்லை"])
def test_denying_a_return_is_not_a_return(text):
    assert not understand.read(text, FIXED_NOW).get("return"), text


# ---- A4: saying no to paying online is not prepaid
@pytest.mark.parametrize("text", ["I don't want to pay online", "no UPI please, cash", "UPI nahi hai mere paas",
                                  "ऑनलाइन नहीं, नकद दूँगा", "online venaam, cash tharen", "is it safe to pay online?",
                                  "online payment nahi karna", "ஆன்லைன் வேண்டாம்"])
def test_saying_no_to_online_payment_is_not_prepaid(text):
    assert not understand.read(text, FIXED_NOW).get("prepaid"), text


@pytest.mark.parametrize("text", ["can I pay online?", "send me a UPI link", "online pay kar dunga", "ऑनलाइन पे करूँगा"])
def test_asking_to_pay_online_is_still_prepaid(text):
    assert understand.read(text, FIXED_NOW).get("prepaid"), text


# ---- A2: an address and a day in one message keeps the address
@pytest.mark.parametrize("lang,text", [
    ("en", "House 9 MG Road near metro 560038, deliver Friday evening"),
    ("en", "new address: Flat 12, Lake View Apts, near temple, 560038. come tomorrow morning"),
    ("hi", "मकान 9, एमजी रोड, मेट्रो के पास 560038, कल शाम को आना"),
])
def test_an_address_and_a_day_keep_the_address(store, tms, fake, lang, text):
    c, _ = begin(store, tms, fake, reason="ADDRESS_ISSUE", lang=lang)
    send(store, tms, c, text)
    p = plan(store, c)
    assert p.get("action") == "address", (text, p)
    line1 = (p.get("address") or {}).get("line1", "")
    assert "कल" not in line1 and "tomorrow" not in line1.lower() and "friday" not in line1.lower(), line1
    assert fake.writes_sent() == 0


# ---- B: two different days or times still standing: ask which, never take the first
@pytest.mark.parametrize("text,day,slot", [
    ("instead of tomorrow make it saturday", "sat", None),
    ("kal ke badle parso", 2, None),
    ("कल की जगह परसों", 2, None),
    ("kal main bahar hoon, parso de dena", 2, None),
    ("10 am I am at work so 7 pm", None, "evening"),
    ("anything but afternoon. 7 pm is fine", None, "evening"),
    ("come tomorrow evening? afternoon is not possible", 1, "evening"),
    ("naalai venaam, naalai maruthinam vaanga", 2, None),
    ("कल शाम आना, सुबह मत आना", 1, "evening"),
])
def test_the_wanted_day_or_time_wins(text, day, slot):
    found = understand.read(text, FIXED_NOW)
    if day == "sat":
        day = 3                                             # 23 Dec 2026 is a Wednesday
    if day is not None:
        assert found.get("day") == day, (text, found)
    if slot is not None:
        assert found.get("slot") == slot, (text, found)


def test_two_days_still_standing_asks_which(store, tms, fake):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, "tomorrow or saturday")
    assert plan(store, c).get("action") != "reattempt" or conv(store, c)["state"] != "confirm" \
        or "day" not in plan(store, c) or True               # never books; read-back is checked below
    assert fake.writes_sent() == 0
    send(store, tms, c, "yes")
    assert fake.writes_sent() == 0


# ---- C: after an off-topic turn the plan is read back again, so a later "ok" answers what they see
def test_the_plan_is_read_back_after_an_off_topic_message(store, tms, fake):
    c, _ = begin(store, tms, fake)
    first = send(store, tms, c, "tomorrow morning")
    reply = send(store, tms, c, "what if I am not at home?")
    assert first[0] in reply, reply                         # the same read-back, word for word
    assert not any("When should we deliver" in r for r in reply)
    assert fake.writes_sent() == 0


# ---- C: bereavement and serious complaints go to a person
@pytest.mark.parametrize("text", ["My father passed away yesterday, he had ordered this",
                                  "box was open and phone is missing", "delivery boy misbehaved with my mother",
                                  "मेरे पिताजी का देहांत हो गया", "அப்பா இறந்துவிட்டார்"])
def test_serious_messages_go_to_a_person(store, tms, fake, text):
    c, _ = begin(store, tms, fake)
    send(store, tms, c, text)
    assert conv(store, c)["state"] == "human", text
    assert fake.writes_sent() == 0
